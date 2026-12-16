import dataclasses
from concurrent.futures import ThreadPoolExecutor

import pytest
from shared import do_run, make_task, start_next_run, task_service
from sqlalchemy.exc import OperationalError

from capri.core.agent.usage import TokenUsage
from capri.core.tasks.dto import RunStatus, TaskDTO, TaskStatus
from capri.core.tasks.run_store import RunStore
from capri.core.tasks.task_store import TaskStore

REQUEST = TaskDTO(instruction="Fix the bug", repos=["owner/repo"], model="model-a")


class StepAgent:
    """Takes steps until it's told to stop, calling on_step before each."""

    def __init__(self, on_step=lambda step: None, max_steps=1000):
        self.on_step = on_step
        self.max_steps = max_steps
        self.steps = 0

    def tokens(self):
        return TokenUsage()

    def start(self, is_stopping, save_history=None):
        while self.steps < self.max_steps:
            self.on_step(self.steps)
            self.steps += 1
            if is_stopping():
                yield {"type": "ai", "content": "partial"}
                return
        yield {"type": "ai", "content": "done"}


@pytest.fixture
def tasks(tmp_path):
    return TaskStore(tmp_path / "tasks.db")


@pytest.fixture
def runs(tmp_path):
    return RunStore(tmp_path / "tasks.db")


@pytest.fixture
def run(tasks, runs):
    tasks.create_task(REQUEST)
    return start_next_run(runs)


def statuses(tasks, runs, run):
    """The task's and run's status, which should match."""
    latest = runs.list_runs(run.task_id, 1)["items"][0]
    assert latest.id == run.id
    return tasks.get_task(run.task_id).status, latest.status


def test_pending_task_is_cancelled_immediately_and_never_runs(tasks, runs):
    task_id = tasks.create_task(REQUEST)
    assert tasks.cancel_task(task_id)
    assert tasks.get_task(task_id).status == TaskStatus.CANCELLED
    assert start_next_run(runs) is None
    assert not tasks.cancel_task(task_id)


def test_cancelling_a_queued_retry_restores_the_latest_runs_status(tasks, runs, run):
    task_service(runs).finish_run(run.id, RunStatus.FAILED, "broken")
    tasks.retry_task(run.task_id)
    assert tasks.cancel_task(run.task_id)
    assert statuses(tasks, runs, run) == (TaskStatus.FAILED, TaskStatus.FAILED)
    assert start_next_run(runs) is None


def test_running_task_stays_locked_until_it_has_stopped(tasks, runs, run):
    assert tasks.cancel_task(run.task_id)
    assert tasks.cancel_task(run.task_id)
    cancelling = (TaskStatus.CANCELLING, TaskStatus.CANCELLING)
    assert statuses(tasks, runs, run) == cancelling
    assert not tasks.delete_task(run.task_id)
    assert not tasks.retry_task(run.task_id)

    assert task_service(runs).list_unfinished_runs() == [run.id]
    task_service(runs).recover_runs(max_interruptions=0)
    assert task_service(runs).list_unfinished_runs() == []
    cancelled = (TaskStatus.CANCELLED, TaskStatus.CANCELLED)
    assert statuses(tasks, runs, run) == cancelled
    assert [log["type"] for log in runs.get_logs(run.id)] == ["cancelled"]
    assert tasks.retry_task(run.task_id)
    assert start_next_run(runs).task_id == run.task_id


def test_finished_tasks_cannot_be_cancelled(tasks, runs):
    for finished in (TaskStatus.SUCCESS, TaskStatus.FAILED):
        tasks.create_task(REQUEST)
        run = start_next_run(runs)
        task_service(runs).finish_run(run.id, finished, "done")
        assert not tasks.cancel_task(run.task_id)
        assert statuses(tasks, runs, run) == (finished, finished)
    assert not tasks.cancel_task("missing")


def test_a_task_is_either_started_or_cancelled(tasks, runs):
    for _ in range(10):
        task_id = tasks.create_task(REQUEST)
        with ThreadPoolExecutor(2) as pool:
            start = pool.submit(start_next_run, runs)
            assert pool.submit(tasks.cancel_task, task_id).result()
        started = start.result() is not None
        expected = TaskStatus.CANCELLING if started else TaskStatus.CANCELLED
        assert tasks.get_task(task_id).status == expected
        task_service(runs).recover_runs(max_interruptions=0)


def test_cancelling_stops_the_run_at_its_next_step(tasks, runs, run):
    def on_step(step):
        if step == 2:
            tasks.cancel_task(run.task_id)

    agent = StepAgent(on_step)
    do_run(run, agent, task_service(runs))
    assert agent.steps == 3
    cancelled = (TaskStatus.CANCELLED, TaskStatus.CANCELLED)
    assert statuses(tasks, runs, run) == cancelled


def test_result_is_kept_if_the_run_finishes_first(tasks, runs, run):
    class FinishingAgent:
        def tokens(self):
            return TokenUsage()

        def start(self, is_stopping, save_history=None):
            # After its last check of is_stopping
            tasks.cancel_task(run.task_id)
            yield {"type": "ai", "content": "done"}

    do_run(run, FinishingAgent(), task_service(runs))
    saved = runs.list_runs(run.task_id, 1)["items"][0]
    assert (saved.status, saved.result) == (TaskStatus.SUCCESS, "done")


def test_database_errors_do_not_stop_a_run(runs, run, monkeypatch):
    def fail(run_id):
        raise OperationalError(None, None, Exception("database is locked"))

    monkeypatch.setattr(runs, "is_cancelling", fail)
    do_run(run, StepAgent(max_steps=3), task_service(runs))
    saved = runs.list_runs(run.task_id, 1)["items"][0]
    assert (saved.status, saved.result) == (TaskStatus.SUCCESS, "done")


def test_a_run_past_its_timeout_stops_and_fails(tasks, runs, run):
    do_run(
        dataclasses.replace(run, timeout_minutes=0.001), StepAgent(), task_service(runs)
    )
    saved = runs.list_runs(run.task_id, 1)["items"][0]
    assert saved.status == TaskStatus.FAILED
    assert saved.result == (
        "Stopped after the 0.001-minute timeout. You can change it in the task's"
        " advanced settings."
    )


@pytest.mark.parametrize("task_status", [TaskStatus.PENDING, TaskStatus.RUNNING])
def test_cancel_api(client, tmp_path, task_status):
    task_id = make_task(tmp_path / "test.db", task_status)
    assert client.post(f"/tasks/{task_id}/cancel").status_code == 202


def test_cancel_api_rejects_finished_and_missing_tasks(client, tmp_path):
    assert client.post("/tasks/id/cancel").status_code == 404
    task_id = make_task(tmp_path / "test.db", TaskStatus.SUCCESS)
    assert client.post(f"/tasks/{task_id}/cancel").status_code == 409
