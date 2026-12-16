from datetime import UTC, datetime, timedelta

import pytest
from shared import start_next_run, task_service

from capri.core.db.engine import connect
from capri.core.tasks.dto import RunStatus, TaskDTO, TaskStatus
from capri.core.tasks.run_store import RunStore
from capri.core.tasks.schedule import next_run
from capri.core.tasks.task_store import TaskStore

TASK = {"instruction": "Update packages", "repos": ["owner/repo"], "model": "model-a"}
HOURLY = TaskDTO(**(TASK | {"schedule": "0 * * * *"}))
ONE_TIME = TaskDTO(**(TASK))


@pytest.fixture
def path(tmp_path):
    return tmp_path / "tasks.db"


@pytest.fixture
def tasks(path):
    return TaskStore(path)


@pytest.fixture
def runs(path):
    return RunStore(path)


@pytest.fixture
def make_due(path):
    def make_due(task_id, minutes=1):
        due = datetime.now(UTC) - timedelta(minutes=minutes)
        with connect(path) as conn:
            conn.execute(
                "UPDATE tasks SET next_run_at = ? WHERE id = ?",
                (due.isoformat(timespec="microseconds"), task_id),
            )

    return make_due


def is_in_future(task):
    return datetime.fromisoformat(task.next_run_at) > datetime.now(UTC)


@pytest.mark.parametrize(
    ("cron", "after", "expected"),
    [
        ("15 * * * *", "2026-12-01T10:15", "2026-12-01T11:15"),
        ("0 9 * * *", "2026-12-01T10:00", "2026-12-02T09:00"),
        ("0 9 * * 1,5", "2026-12-01T10:00", "2026-12-04T09:00"),
        ("0 9 * * 0", "2026-12-01T10:00", "2026-12-06T09:00"),
        ("0 9 28 * *", "2026-12-28T09:00", "2027-01-28T09:00"),
        ("* * * * *", "2026-12-01T10:16", "2026-12-01T10:17"),
        ("*/15 * * * *", "2026-12-01T10:16", "2026-12-01T10:30"),
        ("*/30 * * * *", "2026-12-01T10:45", "2026-12-01T11:00"),
    ],
)
def test_next_run(cron, after, expected):
    start = datetime.fromisoformat(after).replace(tzinfo=UTC)
    assert next_run(cron, "UTC", start).isoformat()[:16] == expected


def test_next_run_keeps_its_local_time_when_the_clocks_change():
    # Sydney changes from UTC+10 to UTC+11 on 4 October 2026
    before = next_run(
        "0 9 * * *", "Australia/Sydney", datetime(2026, 10, 2, tzinfo=UTC)
    )
    after = next_run("0 9 * * *", "Australia/Sydney", datetime(2026, 10, 4, tzinfo=UTC))
    assert (before.hour, after.hour) == (23, 22)


@pytest.mark.parametrize(
    "change",
    [
        {"schedule": "*/0 * * * *"},
        {"schedule": "*/60 * * * *"},
        {"schedule": "5/15 * * * *"},
        {"schedule": "0,30 * * * *"},
        {"schedule": "0 0 9 * * *"},
        {"schedule": "0 9 1 1 *"},
        {"schedule": "60 * * * *"},
        {"schedule": "0 9 * * 9"},
        {"schedule": ""},
        {"timezone": "Mars/Base"},
        {"timezone": "../etc/passwd"},
    ],
)
def test_api_rejects_invalid_schedules(client, task_store, change):
    body = TASK | {"schedule": "0 9 * * *", "timezone": "UTC"}
    assert client.post("/tasks", json=body | change).status_code == 422
    assert task_store.list_tasks(10, 0)["total"] == 0
    assert client.post("/tasks", json=body).status_code == 202


@pytest.mark.parametrize("schedule", ["* * * * *", "*/15 * * * *", "*/30 * * * *"])
def test_api_accepts_minute_schedules(client, task_store, schedule):
    body = TASK | {"schedule": schedule}
    response = client.post("/tasks", json=body)
    assert response.status_code == 202
    assert task_store.get_task(response.json()["id"]).schedule == schedule


def test_scheduled_task_waits_until_it_is_due(tasks, runs, make_due):
    task_id = tasks.create_task(HOURLY)
    task = tasks.get_task(task_id)
    assert (task.status, task.schedule) == (TaskStatus.SCHEDULED, "0 * * * *")
    assert is_in_future(task)
    assert start_next_run(runs) is None

    make_due(task_id)
    run = start_next_run(runs)
    assert run.task_id == task_id
    assert is_in_future(tasks.get_task(task_id))
    task_service(runs).finish_run(run.id, RunStatus.SUCCESS, "done")
    assert tasks.get_task(task_id).status == TaskStatus.SUCCESS
    assert start_next_run(runs) is None


@pytest.mark.parametrize("status", [TaskStatus.SUCCESS, TaskStatus.FAILED])
def test_runs_again_whatever_the_last_result(tasks, runs, make_due, status):
    task_id = tasks.create_task(HOURLY)
    for _ in range(2):
        make_due(task_id)
        task_service(runs).finish_run(start_next_run(runs).id, status, "result")
    assert runs.list_runs(task_id, 10)["total"] == 2


def test_due_tasks_go_first_then_one_time_tasks(tasks, runs, make_due):
    one_time = tasks.create_task(ONE_TIME)
    recent, oldest, waiting = (tasks.create_task(HOURLY) for _ in range(3))
    make_due(recent, minutes=1)
    make_due(oldest, minutes=5)
    started = [start_next_run(runs).task_id for _ in range(3)]
    assert started == [oldest, recent, one_time]
    assert start_next_run(runs) is None
    assert tasks.get_task(waiting).status == TaskStatus.SCHEDULED


def test_missed_times_run_once(tasks, runs, make_due):
    task_id = tasks.create_task(HOURLY)
    make_due(task_id, minutes=60 * 24 * 3)
    task_service(runs).finish_run(start_next_run(runs).id, RunStatus.SUCCESS, "done")
    assert start_next_run(runs) is None


@pytest.mark.parametrize("interrupted", [False, True])
def test_times_during_its_own_run_are_skipped(tasks, runs, make_due, interrupted):
    task_id = tasks.create_task(HOURLY)
    make_due(task_id)
    run = start_next_run(runs)
    make_due(task_id)
    assert start_next_run(runs) is None

    if interrupted:
        task_service(runs).recover_runs(max_interruptions=0)
        assert start_next_run(runs).id == run.id
    task_service(runs).finish_run(run.id, RunStatus.SUCCESS, "done")
    assert start_next_run(runs) is None
    assert is_in_future(tasks.get_task(task_id))


def test_cancelling_a_run_keeps_the_schedule(tasks, runs, make_due):
    task_id = tasks.create_task(HOURLY)
    assert not tasks.cancel_task(task_id)
    make_due(task_id)
    start_next_run(runs)
    assert tasks.cancel_task(task_id)
    make_due(task_id)
    assert start_next_run(runs) is None
    task_service(runs).recover_runs(max_interruptions=0)
    assert tasks.get_task(task_id).status == TaskStatus.CANCELLED

    make_due(task_id)
    assert start_next_run(runs).task_id == task_id


def test_failed_scheduled_task_can_be_retried_before_one_time_tasks(
    tasks, runs, make_due
):
    tasks.create_task(ONE_TIME)
    task_id = tasks.create_task(HOURLY)
    make_due(task_id)
    task_service(runs).finish_run(start_next_run(runs).id, RunStatus.FAILED, "broken")
    assert tasks.retry_task(task_id)
    assert start_next_run(runs).task_id == task_id


def test_deleting_a_task_stops_its_schedule(tasks, runs, make_due):
    task_id = tasks.create_task(HOURLY)
    make_due(task_id)
    assert tasks.delete_task(task_id)
    assert start_next_run(runs) is None


def test_no_run_starts_for_a_task_deleted_while_starting(tasks, runs, monkeypatch):
    tasks.create_task(ONE_TIME)
    create_run = runs.create_run

    def delete_then_create(task_id, model):
        assert tasks.delete_task(task_id)
        return create_run(task_id, model)

    monkeypatch.setattr(runs, "create_run", delete_then_create)
    assert start_next_run(runs) is None
    assert runs.list_unfinished_runs() == []
