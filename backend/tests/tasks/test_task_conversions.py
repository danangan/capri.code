"""Ported from backend-go's task_store_test.go: changing a task between one-time and
scheduled, disabling it, and what lists show."""

import pytest

from capri.core.db.engine import connect
from capri.core.tasks.dto import UNFINISHED, RunStatus, TaskDTO, TaskStatus
from capri.core.tasks.run_store import RunStore
from capri.core.tasks.service import TaskService
from capri.core.tasks.task_store import TaskStore

DAILY = "0 9 * * *"


@pytest.fixture
def path(tmp_path):
    return tmp_path / "tasks.db"


@pytest.fixture
def store(path):
    return TaskStore(path)


@pytest.fixture
def runs(path):
    return RunStore(path)


def set_queued(path, task_id, queued: bool):
    with connect(path) as conn:
        conn.execute("UPDATE tasks SET queued = ? WHERE id = ?", (queued, task_id))


def is_queued(path, task_id) -> bool:
    with connect(path) as conn:
        [queued] = conn.execute(
            "SELECT queued FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
    return bool(queued)


def startable(store) -> list[str]:
    return [task.id for task in store.list_startable_tasks()]


def finished_run(runs, task_id, status: RunStatus):
    run_id = runs.create_run(task_id)
    runs.update_run(
        run_id,
        status=status,
        result=str(status),
        finished_at="2026-01-01T00:00:00Z",
        if_status=UNFINISHED,
    )


def test_the_status_filter_uses_the_latest_run(store, runs, path):
    def create(title, schedule=None):
        return store.create_task(
            TaskDTO(title=title, instruction=title, schedule=schedule)
        )

    done, failed, pending = create("done"), create("failed"), create("pending")
    scheduled, cancelled = create("scheduled", DAILY), create("cancelled")
    for task_id, status in ((done, RunStatus.SUCCESS), (failed, RunStatus.FAILED)):
        finished_run(runs, task_id, status)
        # As starting a run does
        set_queued(path, task_id, False)
    # One-time, not queued and without runs
    set_queued(path, cancelled, False)

    page = store.list_tasks(50, 0, "", [TaskStatus.SUCCESS])
    assert [(t.id, t.status) for t in page["items"]] == [(done, TaskStatus.SUCCESS)]
    assert page["total"] == 1

    page = store.list_tasks(50, 0, "", [TaskStatus.FAILED, TaskStatus.PENDING])
    assert {t.id: t.status for t in page["items"]} == {
        failed: TaskStatus.FAILED,
        pending: TaskStatus.PENDING,
    }

    every = {t.id: t.status for t in store.list_tasks(50, 0)["items"]}
    assert len(every) == 5
    assert every[scheduled] == TaskStatus.SCHEDULED
    assert every[cancelled] == TaskStatus.CANCELLED


def test_a_pending_one_time_task_becoming_disabled_and_scheduled_is_not_queued(
    store, path
):
    task_id = store.create_task(TaskDTO(instruction="Once"))
    assert store.update_task(
        task_id,
        TaskDTO(
            instruction="Once", schedule="0 9 * * 1", timezone="UTC", disabled=True
        ),
    )
    task = store.get_task(task_id)
    assert (task.status, task.disabled, task.next_run_at) == (
        TaskStatus.SCHEDULED,
        True,
        None,
    )
    assert not is_queued(path, task_id)

    # Enabled, it follows its schedule rather than running now
    assert store.set_disabled(task_id, False)
    task = store.get_task(task_id)
    assert (task.status, task.disabled) == (TaskStatus.SCHEDULED, False)
    assert task.next_run_at is not None
    assert not is_queued(path, task_id)
    assert startable(store) == []


def test_a_finished_one_time_task_becoming_scheduled_keeps_its_status(
    store, runs, path
):
    service = TaskService(store, runs)
    task_id = store.create_task(TaskDTO(instruction="Once"))
    assert store.mark_started(task_id)
    service.finish_run(runs.create_run(task_id), RunStatus.SUCCESS, "ok")
    assert store.get_task(task_id).status == TaskStatus.SUCCESS
    assert not is_queued(path, task_id)

    assert store.update_task(
        task_id, TaskDTO(instruction="Once", schedule="0 9 * * 1", timezone="UTC")
    )
    task = store.get_task(task_id)
    assert task.schedule and task.next_run_at and not task.disabled
    assert task.status == TaskStatus.SUCCESS
    assert not is_queued(path, task_id)
    assert startable(store) == []


@pytest.mark.parametrize("queued", [True, False])
def test_disabling_a_scheduled_task_by_updating_it_unqueues_it(store, path, queued):
    task_id = store.create_task(TaskDTO(instruction="Daily", schedule=DAILY))
    if queued:
        set_queued(path, task_id, True)
        assert store.get_task(task_id).status == TaskStatus.PENDING
    assert store.update_task(
        task_id, TaskDTO(instruction="Daily", schedule=DAILY, disabled=True)
    )
    task = store.get_task(task_id)
    assert (task.status, task.disabled) == (TaskStatus.SCHEDULED, True)
    assert not is_queued(path, task_id)
    assert task_id not in startable(store)


@pytest.mark.parametrize("disabled", [None, True])
def test_a_never_run_scheduled_task_becoming_one_time_is_queued(store, path, disabled):
    task_id = store.create_task(
        TaskDTO(instruction="Daily", schedule=DAILY, disabled=disabled)
    )
    assert store.update_task(task_id, TaskDTO(instruction="Daily"))
    task = store.get_task(task_id)
    assert (task.status, task.schedule, task.disabled) == (
        TaskStatus.PENDING,
        None,
        False,
    )
    assert is_queued(path, task_id)
    assert startable(store) == [task_id]


def test_a_queued_scheduled_task_becoming_one_time_stays_queued(store, path):
    task_id = store.create_task(TaskDTO(instruction="Daily", schedule=DAILY))
    set_queued(path, task_id, True)
    assert store.update_task(task_id, TaskDTO(instruction="Daily"))
    assert store.get_task(task_id).status == TaskStatus.PENDING
    assert is_queued(path, task_id)


def test_a_pending_one_time_task_becoming_scheduled_follows_its_schedule(store, path):
    task_id = store.create_task(TaskDTO(instruction="Once"))
    assert store.get_task(task_id).status == TaskStatus.PENDING
    assert store.update_task(task_id, TaskDTO(instruction="Once", schedule=DAILY))
    task = store.get_task(task_id)
    assert task.status == TaskStatus.SCHEDULED
    assert task.schedule and task.next_run_at
    assert not is_queued(path, task_id)


def test_an_empty_timezone_is_stored_as_utc(store):
    task = TaskDTO(instruction="Daily", schedule=DAILY, timezone="")
    task_id = store.create_task(task)
    assert store.get_task(task_id).timezone == "UTC"
    assert store.get_task(task_id).next_run_at
    assert store.update_task(task_id, task)
    assert store.get_task(task_id).timezone == "UTC"
    assert store.get_task(task_id).next_run_at


def test_lists_have_the_latest_runs_start(store, runs, path):
    ran = store.create_task(TaskDTO(title="ran", instruction="ran"))
    store.create_task(TaskDTO(title="new", instruction="new"))
    run_id = runs.create_run(ran)
    with connect(path) as conn:
        [started] = conn.execute(
            "SELECT started_at FROM runs WHERE id = ?", (run_id,)
        ).fetchone()
    last_runs = {t.id: t.last_run_at for t in store.list_tasks(50, 0)["items"]}
    assert last_runs.pop(ran) == started
    assert list(last_runs.values()) == [None]
