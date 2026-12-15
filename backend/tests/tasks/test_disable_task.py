from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from shared import start_next_run, task_service

from capri.core.db.engine import connect
from capri.core.tasks.dto import RunStatus, TaskDTO, TaskStatus
from capri.core.tasks.run_store import RunStore
from capri.core.tasks.task_fields import TaskFields, validate_task
from capri.core.tasks.task_store import TaskStore

TASK = {"instruction": "Update packages", "repos": ["owner/repo"], "model": "model-a"}
HOURLY = TaskDTO(**(TASK | {"schedule": "0 * * * *"}))


@pytest.fixture
def path(tmp_path):
    """The client fixture's database too."""
    return tmp_path / "test.db"


@pytest.fixture
def tasks(path):
    return TaskStore(path)


@pytest.fixture
def runs(path):
    return RunStore(path)


@pytest.fixture
def make_due(path):
    def make_due(task_id):
        due = datetime.now(UTC) - timedelta(minutes=1)
        with connect(path) as conn:
            conn.execute(
                "UPDATE tasks SET next_run_at = ? WHERE id = ?",
                (due.isoformat(timespec="microseconds"), task_id),
            )

    return make_due


def test_disabled_task_is_not_run(tasks, runs, make_due):
    task_id = tasks.create_task(HOURLY)
    assert tasks.set_disabled(task_id, True)
    make_due(task_id)
    assert start_next_run(runs) is None
    task = tasks.get_task(task_id)
    assert task.disabled
    assert task.status == TaskStatus.SCHEDULED


def test_disabling_clears_the_next_run_and_enabling_schedules_it_from_now(tasks):
    task_id = tasks.create_task(HOURLY)
    tasks.set_disabled(task_id, True)
    assert tasks.get_task(task_id).next_run_at is None
    tasks.set_disabled(task_id, False)
    task = tasks.get_task(task_id)
    assert not task.disabled
    assert datetime.fromisoformat(task.next_run_at) > datetime.now(UTC)


def test_enabling_an_enabled_task_keeps_a_due_run(tasks, runs, make_due):
    task_id = tasks.create_task(HOURLY)
    make_due(task_id)
    assert not tasks.set_disabled(task_id, False)
    run = start_next_run(runs)
    assert run and run.task_id == task_id


def test_disabling_takes_a_retry_out_of_the_queue(tasks, runs, make_due):
    task_id = tasks.create_task(HOURLY)
    make_due(task_id)
    task_service(runs).finish_run(start_next_run(runs).id, RunStatus.FAILED, "broken")
    assert tasks.retry_task(task_id)
    tasks.set_disabled(task_id, True)
    assert start_next_run(runs) is None
    assert not tasks.retry_task(task_id)


def test_a_run_in_progress_finishes_without_scheduling_another(tasks, runs, make_due):
    task_id = tasks.create_task(HOURLY)
    make_due(task_id)
    run = start_next_run(runs)
    tasks.set_disabled(task_id, True)
    task_service(runs).finish_run(run.id, RunStatus.SUCCESS, "done")
    task = tasks.get_task(task_id)
    assert task.status == TaskStatus.SUCCESS
    assert task.next_run_at is None


def test_a_one_time_task_cannot_be_disabled(tasks):
    task_id = tasks.create_task(TaskDTO(**(TASK)))
    assert not tasks.set_disabled(task_id, True)
    with pytest.raises(ValueError, match="only a scheduled task"):
        validate_task(TaskFields(**(TASK | {"disabled": True})))


def test_a_task_can_be_created_disabled(tasks, runs):
    task_id = tasks.create_task(replace(HOURLY, disabled=True))
    task = tasks.get_task(task_id)
    assert task.disabled and task.next_run_at is None


def test_updating_keeps_it_disabled_unless_asked(tasks):
    task_id = tasks.create_task(HOURLY)
    tasks.set_disabled(task_id, True)
    tasks.update_task(task_id, HOURLY)
    assert tasks.get_task(task_id).disabled
    tasks.update_task(task_id, replace(HOURLY, disabled=False))
    assert not tasks.get_task(task_id).disabled


def test_removing_the_schedule_enables_it(tasks):
    task_id = tasks.create_task(HOURLY)
    tasks.set_disabled(task_id, True)
    tasks.update_task(task_id, TaskDTO(**(TASK)))
    assert not tasks.get_task(task_id).disabled


def test_disable_api(client, tasks, runs, make_due):
    task_id = tasks.create_task(HOURLY)
    make_due(task_id)
    task_service(runs).finish_run(start_next_run(runs).id, RunStatus.FAILED, "broken")
    assert client.post(f"/tasks/{task_id}/disable").status_code == 202
    assert client.get(f"/tasks/{task_id}").json()["disabled"]
    response = client.post(f"/tasks/{task_id}/retry")
    assert response.status_code == 409
    assert response.json()["detail"] == "Enable the task to run it"
    assert client.post(f"/tasks/{task_id}/enable").status_code == 202
    assert client.post(f"/tasks/{task_id}/retry").status_code == 202
    assert client.post("/tasks/missing/disable").status_code == 404
