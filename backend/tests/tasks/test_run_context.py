"""Ported from backend-go's run_context_test.go."""

import json

import pytest

from capri.core.tasks.dto import RunStatus, TaskDTO
from capri.core.tasks.run_context import DEFAULT_MAX_RUNS, MAX_RUNS, RunContextTools
from capri.core.tasks.run_store import RunStore
from capri.core.tasks.service import TaskService
from capri.core.tasks.task_store import TaskStore


@pytest.fixture
def runs(tmp_path):
    return RunStore(tmp_path / "runs.db")


@pytest.fixture
def service(tmp_path, runs):
    return TaskService(TaskStore(tmp_path / "runs.db"), runs)


@pytest.fixture
def task_id(service):
    return service.create_task(TaskDTO(instruction="Say hello"))


def finished(service, runs, task_id, status=RunStatus.SUCCESS, result=None) -> str:
    run_id = runs.create_run(task_id)
    service.finish_run(run_id, status, result)
    return run_id


def start_run(service, runs, task_id) -> RunContextTools:
    """The unfinished run the tools read as the current one."""
    return RunContextTools(service, runs.create_run(task_id))


def test_the_current_run_names_the_run_and_its_task(service, runs, task_id):
    tools = start_run(service, runs, task_id)
    detail = json.loads(tools.current())
    assert (detail["run_id"], detail["task_id"]) == (tools.run_id, task_id)
    assert detail["status"] == RunStatus.RUNNING
    assert detail["started_at"] and detail["elapsed"]


def test_run_detail_refuses_another_tasks_run(service, runs, task_id):
    other = runs.create_run(service.create_task(TaskDTO(instruction="Other")))
    tools = start_run(service, runs, task_id)
    with pytest.raises(ValueError, match="isn't this task's"):
        tools.detail(other)


def test_previous_runs_are_newest_first_without_the_current_one(service, runs, task_id):
    earlier = [finished(service, runs, task_id) for _ in range(3)]
    tools = start_run(service, runs, task_id)
    listed = tools.previous()
    positions = [listed.index(run_id) for run_id in earlier]
    assert positions == sorted(positions, reverse=True)
    assert tools.run_id not in listed
    assert RunStatus.SUCCESS in listed


def test_previous_runs_filter_and_limit(service, runs, task_id):
    successful = finished(service, runs, task_id)
    failed = finished(service, runs, task_id, RunStatus.FAILED, "it broke")
    tools = start_run(service, runs, task_id)
    for listed in (tools.previous(0, RunStatus.FAILED), tools.previous(1)):
        assert failed in listed and successful not in listed
    with pytest.raises(ValueError):
        tools.previous(0, "nonsense")


def test_previous_runs_says_when_there_are_none(service, runs, task_id):
    assert "first run" in start_run(service, runs, task_id).previous()


def test_run_detail_returns_the_result_and_usage(service, runs, task_id):
    earlier = runs.create_run(task_id)
    service.add_usage(earlier, 314000, 4500, 21300)
    service.finish_run(earlier, RunStatus.SUCCESS, "Done: opened a pull request")
    detail = json.loads(start_run(service, runs, task_id).detail(earlier))
    assert detail["result"] == "Done: opened a pull request"
    assert detail["status"] == RunStatus.SUCCESS and detail["finished_at"]
    assert (detail["input_tokens"], detail["output_tokens"]) == (314000, 4500)


def test_run_detail_says_when_the_run_does_not_exist(service, runs, task_id):
    with pytest.raises(ValueError):
        start_run(service, runs, task_id).detail("no-such-run")


def test_previous_runs_lists_at_most_fifty(service, runs, task_id):
    """A task with many runs can't fill the context window."""
    for _ in range(MAX_RUNS + 2):
        finished(service, runs, task_id)
    tools = start_run(service, runs, task_id)
    assert tools.previous(500).count("\n- ") == MAX_RUNS
    assert tools.previous().count("\n- ") == DEFAULT_MAX_RUNS
