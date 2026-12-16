"""Ported from backend-go's run_store_test.go, missing_run_test.go,
service_disable_test.go and task_search_repos_test.go."""

import pytest

from capri.core.tasks.dto import UNFINISHED, RunResult, RunStatus, TaskDTO
from capri.core.tasks.run_store import RunStore
from capri.core.tasks.service import (
    RunNotFoundError,
    TaskConflictError,
    TaskNotFoundError,
    TaskService,
)
from capri.core.tasks.task_store import TaskStore


@pytest.fixture
def path(tmp_path):
    return tmp_path / "runs.db"


@pytest.fixture
def tasks(path):
    return TaskStore(path)


@pytest.fixture
def runs(path):
    return RunStore(path)


@pytest.fixture
def service(tasks, runs):
    return TaskService(tasks, runs)


def new_run(tasks, runs, instruction="Say hello", model=None):
    return runs.create_run(tasks.create_task(TaskDTO(instruction=instruction)), model)


def test_latest_log_is_the_newest_one(tasks, runs):
    run_id = new_run(tasks, runs)
    assert runs.get_latest_log(run_id) is None
    for content in ("first", "second"):
        runs.add_log(run_id, {"type": "ai", "content": content})
    latest = runs.get_latest_log(run_id)
    assert latest["content"] == "second"
    assert latest["seq"] is not None


def contents(page):
    return [log["content"] for log in page["items"]]


def test_log_pages_oldest_first_by_default(tasks, runs):
    run_id = new_run(tasks, runs)
    for content in ("first", "second", "third"):
        runs.add_log(run_id, {"type": "ai", "content": content})

    page = runs.get_log_page(run_id, 2, 0, "asc", "")
    assert (contents(page), page["total"]) == (["first", "second"], 3)
    assert contents(runs.get_log_page(run_id, 2, 2, "asc", "")) == ["third"]
    newest = runs.get_log_page(run_id, 1, 0, "desc", "")
    assert (contents(newest), newest["total"]) == (["third"], 3)

    other = new_run(tasks, runs, "Say goodbye")
    assert runs.get_log_page(other, 10, 0, "asc", "") == {"items": [], "total": 0}

    matched = runs.get_log_page(run_id, 10, 0, "asc", "SEC")
    assert (contents(matched), matched["total"]) == (["second"], 1)
    missing = runs.get_log_page(run_id, 10, 0, "asc", "missing")
    assert missing == {"items": [], "total": 0}
    whitespace = runs.get_log_page(run_id, 10, 0, "asc", "   ")
    assert contents(whitespace) == ["first", "second", "third"]


def test_run_keeps_its_model_when_the_task_changes(tasks, runs):
    windows = {"first-model": 100000, "second-model": 200000}
    service = TaskService(tasks, runs, context_window=windows.get)
    task_id = service.create_task(TaskDTO(instruction="Do it", model="first-model"))
    run = service.start_next_run()
    assert run
    assert runs.interrupt_run(run.id)

    service.update_task(task_id, TaskDTO(instruction="Do it", model="second-model"))
    resumed = service.start_next_run()
    assert resumed and resumed.model == "first-model"
    assert service.get_run(run.id).model == "first-model"
    [stored] = service.list_runs(task_id, 10, 0, None, "desc")["items"]
    assert (stored.model, stored.context_window) == ("first-model", 100000)

    service.finish_run(run.id, RunStatus.SUCCESS, None)
    assert tasks.retry_task(task_id)
    assert service.start_next_run().model == "second-model"


def test_list_earlier_runs_includes_summary_fields(tasks, runs):
    task_id = tasks.create_task(TaskDTO(instruction="Do it"))
    run_id = runs.create_run(task_id, "model-a")
    runs.add_usage(run_id, 120, 30, 150)
    result = (
        "Done.\n\nPR: https://github.com/o/r/pull/42\n\n```results\n"
        '[{"title":"Pull request","value":"https://github.com/o/r/pull/42"}]\n```'
    )
    assert runs.update_run(
        run_id,
        status=RunStatus.SUCCESS,
        result=result,
        finished_at="2026-01-01T00:00:00Z",
        if_status=UNFINISHED,
    )
    current_id = runs.create_run(task_id)

    [run] = runs.list_earlier_runs(task_id, current_id, 10, None)
    assert run.id == run_id
    tokens = (run.input_tokens, run.output_tokens, run.context_tokens)
    assert tokens == (120, 30, 150)
    assert run.model == "model-a"
    assert run.pr_url == "https://github.com/o/r/pull/42"
    assert run.results == [RunResult("Pull request", "https://github.com/o/r/pull/42")]
    assert len(runs.list_earlier_runs(task_id, current_id, 10, RunStatus.SUCCESS)) == 1
    assert runs.list_earlier_runs(task_id, current_id, 10, RunStatus.FAILED) == []


def test_run_detail_carries_the_task_and_its_context_window(tasks, runs):
    service = TaskService(tasks, runs, context_window=lambda model: 32768)
    task_id = service.create_task(
        TaskDTO(instruction="Do it", title="A title", model="m")
    )
    run_id = runs.create_run(task_id, "m")
    service.add_usage(run_id, 100, 10, 110)
    result = (
        "Done.\n\n```results\n"
        '[{"title":"Pull request","value":"https://github.com/o/r/pull/1"}]\n```'
    )
    service.finish_run(run_id, RunStatus.SUCCESS, result)

    detail = service.get_run_detail(run_id)
    assert (detail.id, detail.status, detail.input_tokens) == (
        run_id,
        RunStatus.SUCCESS,
        100,
    )
    assert detail.context_window == 32768
    assert len(detail.results) == 1 and detail.pr_url
    assert (detail.task.id, detail.task.title) == (task_id, "A title")
    with pytest.raises(RunNotFoundError):
        service.get_run_detail("missing")


def test_missing_run_errors_are_run_not_found(service):
    with pytest.raises(RunNotFoundError):
        service.get_run_logs("missing", 10, 0, "asc", "")
    with pytest.raises(RunNotFoundError):
        service.search_run_logs("missing", "x", 10, 0)
    with pytest.raises(RunNotFoundError):
        service.get_latest_run_log("missing")


def test_disable_and_enable_are_idempotent_for_a_scheduled_task(service):
    task_id = service.create_task(TaskDTO(instruction="Daily", schedule="0 9 * * *"))
    service.disable_task(task_id)
    service.disable_task(task_id)
    service.enable_task(task_id)
    service.enable_task(task_id)


def test_disabling_a_one_time_task_conflicts(service):
    task_id = service.create_task(TaskDTO(instruction="Once"))
    with pytest.raises(
        TaskConflictError, match="Only a scheduled task can be disabled or enabled"
    ):
        service.disable_task(task_id)


@pytest.mark.parametrize("action", ["disable_task", "enable_task"])
def test_disabling_or_enabling_a_missing_task_is_not_found(service, action):
    with pytest.raises(TaskNotFoundError):
        getattr(service, action)("nope")


def test_search_matches_any_of_a_tasks_repos(tasks):
    """Search matched only the first, so a task was missing from its own repo's
    results (danangan/capri.code#164)."""
    tasks.create_task(
        TaskDTO(instruction="Multi repo task", repos=["acme/one", "acme/two"])
    )
    tasks.create_task(TaskDTO(instruction="Other task", repo="acme/one"))
    for search in ("acme/one", "acme/two"):
        page = tasks.list_tasks(20, 0, search)
        assert [task.instruction for task in page["items"]] == ["Multi repo task"]
