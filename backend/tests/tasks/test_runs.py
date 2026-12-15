from concurrent.futures import ThreadPoolExecutor

import pytest
from shared import make_task, start_next_run, task_service

from capri.core.tasks.dto import RunResult, RunStatus, TaskDTO, TaskStatus
from capri.core.tasks.run_store import RunStore
from capri.core.tasks.task_store import TaskStore

REQUEST = TaskDTO(instruction="Fix the bug", repos=["owner/repo"], model="model-a")


@pytest.fixture
def path(tmp_path):
    return tmp_path / "tasks.db"


@pytest.fixture
def tasks(path):
    return TaskStore(path)


@pytest.fixture
def runs(path):
    return RunStore(path)


def contents(logs):
    return [log["content"] for log in logs]


def test_task_has_the_status_of_its_latest_run(tasks, runs):
    task_id = tasks.create_task(REQUEST)
    assert runs.list_runs(task_id, 10) == {"items": [], "total": 0}

    ids = []
    for status in (TaskStatus.FAILED, TaskStatus.SUCCESS):
        run = start_next_run(runs)
        ids.append(run.id)
        assert run == task_service(runs).get_run(run.id)
        assert tasks.get_task(task_id).status == TaskStatus.RUNNING
        task_service(runs).finish_run(run.id, status, f"{status} result")
        assert tasks.get_task(task_id).status == status
        tasks.retry_task(task_id)

    newest, oldest = runs.list_runs(task_id, 10)["items"]
    assert [newest.id, oldest.id] == ids[::-1]
    assert (newest.status, oldest.status) == ("success", "failed")
    assert (newest.result, oldest.result) == ("success result", "failed result")
    assert newest.finished_at >= newest.started_at > oldest.started_at


def test_runs_are_paged_newest_first(tasks, runs):
    task_id, other = tasks.create_task(REQUEST), tasks.create_task(REQUEST)
    ids = []
    for _ in range(5):
        run = start_next_run(runs)
        assert run.task_id == task_id
        task_service(runs).finish_run(run.id, RunStatus.FAILED, "broken")
        ids.insert(0, run.id)
        tasks.retry_task(task_id)

    pages = [runs.list_runs(task_id, 2, offset) for offset in (0, 2, 4, 6)]
    assert [[run.id for run in page["items"]] for page in pages] == [
        ids[:2],
        ids[2:4],
        ids[4:],
        [],
    ]
    assert {page["total"] for page in pages} == {5}
    assert runs.list_runs(other, 2)["total"] == 0


def test_each_run_has_its_own_logs(tasks, runs):
    task_id = tasks.create_task(REQUEST)
    first = start_next_run(runs)
    for content in ("a", "b"):
        runs.add_log(first.id, {"type": "ai", "content": content})
    task_service(runs).finish_run(first.id, RunStatus.FAILED, "broken")
    tasks.retry_task(task_id)
    second = start_next_run(runs)
    runs.add_log(second.id, {"type": "ai", "content": "c"})

    logs = runs.get_logs(first.id)
    assert contents(logs) == ["a", "b", "broken"]
    assert contents(runs.get_logs(first.id, logs[0]["seq"])) == ["b", "broken"]
    assert contents(runs.get_logs(second.id)) == ["c"]


def test_deleting_a_task_deletes_its_runs_and_logs(tasks, runs):
    kept = None
    for _ in range(2):
        task_id = tasks.create_task(REQUEST)
        run = start_next_run(runs)
        task_service(runs).finish_run(run.id, RunStatus.FAILED, "broken")
        kept = kept or run
    assert tasks.delete_task(task_id)
    assert task_service(runs).get_run(run.id) is None
    assert runs.get_logs(run.id) == []
    assert runs.list_runs(task_id, 10)["total"] == 0
    assert contents(runs.get_logs(kept.id)) == ["broken"]


def test_a_finished_run_cannot_change(tasks, runs):
    task_id = tasks.create_task(REQUEST)
    run = start_next_run(runs)
    task_service(runs).finish_run(run.id, RunStatus.SUCCESS, "done")
    task_service(runs).finish_run(run.id, RunStatus.FAILED, "late")
    task_service(runs).recover_runs(max_interruptions=0)
    assert runs.list_runs(task_id, 1)["items"][0].result == "done"
    assert tasks.get_task(task_id).status == TaskStatus.SUCCESS


def test_starts_oldest_first_and_skips_deleted_tasks(tasks, runs):
    ids = [tasks.create_task(REQUEST) for _ in range(3)]
    assert tasks.delete_task(ids[0])
    assert start_next_run(runs).task_id == ids[1]
    assert start_next_run(runs).task_id == ids[2]
    assert start_next_run(runs) is None


def test_concurrent_starts_never_run_the_same_task(tasks, runs):
    ids = {tasks.create_task(REQUEST) for _ in range(20)}
    with ThreadPoolExecutor(8) as pool:
        started = list(pool.map(lambda _: start_next_run(runs), range(30)))
    task_ids = [run.task_id for run in started if run]
    assert len(task_ids) == 20
    assert set(task_ids) == ids


def test_runs_api(client, tmp_path):
    assert client.get("/tasks/id/runs").status_code == 404
    task_id = make_task(tmp_path / "test.db", TaskStatus.SUCCESS)
    page = client.get(f"/tasks/{task_id}/runs").json()
    assert page["total"] == 1
    assert page["items"][0]["status"] == "success"
    page = client.get(f"/tasks/{task_id}/runs?limit=5&offset=10").json()
    assert page == {"items": [], "total": 1}
    assert client.get(f"/tasks/{task_id}/runs?limit=0").status_code == 422
    assert client.get(f"/tasks/{task_id}/runs?offset=-1").status_code == 422


def test_run_reports_the_pr_url_it_found(tasks, runs):
    task_id = tasks.create_task(REQUEST)
    run = start_next_run(runs)
    task_service(runs).finish_run(
        run.id, RunStatus.SUCCESS, "Done https://github.com/o/r/pull/12 thanks"
    )
    item = runs.list_runs(task_id, 1)["items"][0]
    assert item.pr_url == "https://github.com/o/r/pull/12"


def test_run_without_a_pr_url_reports_none(tasks, runs):
    task_id = tasks.create_task(REQUEST)
    run = start_next_run(runs)
    task_service(runs).finish_run(run.id, RunStatus.SUCCESS, "Just a summary")
    assert runs.list_runs(task_id, 1)["items"][0].pr_url is None


def test_runs_can_be_filtered_and_sorted(tasks, runs):
    task_id = tasks.create_task(REQUEST)
    for status in (RunStatus.SUCCESS, RunStatus.FAILED, RunStatus.SUCCESS):
        run = start_next_run(runs)
        task_service(runs).finish_run(run.id, status, "result")
        tasks.retry_task(task_id)
    assert runs.list_runs(task_id, 10)["total"] == 3
    failed = runs.list_runs(task_id, 10, status=RunStatus.FAILED)
    assert failed["total"] == 1
    assert failed["items"][0].status == RunStatus.FAILED
    asc = runs.list_runs(task_id, 10, order="asc")["items"]
    desc = runs.list_runs(task_id, 10, order="desc")["items"]
    assert [r.id for r in asc] == [r.id for r in desc][::-1]


def test_runs_api_rejects_bad_order(client, tmp_path):
    task_id = make_task(tmp_path / "test.db")
    assert client.get(f"/tasks/{task_id}/runs?order=sideways").status_code == 422


def test_run_reports_generic_results(tasks, runs):
    task_id = tasks.create_task(REQUEST)
    run = start_next_run(runs)
    result = (
        "Here is the summary.\n```results\n"
        '[{"title": "Pull request", "value": "https://github.com/o/r/pull/12"},'
        ' {"title": "Answer", "value": "42"}]\n```'
    )
    task_service(runs).finish_run(run.id, RunStatus.SUCCESS, result)
    item = runs.list_runs(task_id, 1)["items"][0]
    assert item.results == [
        RunResult("Pull request", "https://github.com/o/r/pull/12"),
        RunResult("Answer", "42"),
    ]


def test_run_without_results_block_reports_empty(tasks, runs):
    task_id = tasks.create_task(REQUEST)
    run = start_next_run(runs)
    task_service(runs).finish_run(run.id, RunStatus.SUCCESS, "Just text")
    assert runs.list_runs(task_id, 1)["items"][0].results == []
