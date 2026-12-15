from dataclasses import asdict, replace

import pytest
from shared import make_task, start_next_run, task_service

from capri.core.tasks.dto import RunStatus, TaskDTO, TaskStatus
from capri.core.tasks.run_store import RunStore
from capri.core.tasks.task_fields import TaskFields, validate_task
from capri.core.tasks.task_store import TaskStore


def request(instruction="Fix the bug"):
    return TaskDTO(instruction=instruction, repos=["owner/repo"], model="model-a")


@pytest.fixture
def path(tmp_path):
    return tmp_path / "new-folder" / "tasks.db"


@pytest.fixture
def store(path):
    return TaskStore(path)


def test_tasks_persist(store, path):
    task_id = store.create_task(request())
    task = TaskStore(path).get_task(task_id)
    app_set = ("id", "status", "created_at", "updated_at")
    expected = {k: v for k, v in asdict(request()).items() if k not in app_set} | {
        "repo": "owner/repo",
        "timezone": None,
        "next_run_at": None,
        "disabled": False,
        "pinned": False,
    }
    assert {k: getattr(task, k) for k in expected} == expected
    assert task.status == TaskStatus.PENDING
    assert task.created_at.endswith("+00:00")


def test_missing_task(store):
    assert store.get_task("missing") is None
    assert not store.delete_task("missing")
    assert not store.retry_task("missing")


def test_tasks_are_paged_newest_first(store):
    assert store.list_tasks(2) == {"items": [], "total": 0}
    ids = [store.create_task(request()) for _ in range(3)][::-1]
    for offset, expected in [(0, ids[:2]), (2, ids[2:]), (4, [])]:
        page = store.list_tasks(2, offset)
        assert [task.id for task in page["items"]] == expected
        assert page["total"] == 3


def test_title_is_optional(store):
    titled = store.create_task(replace(request(), title="My title"))
    assert store.get_task(titled).title == "My title"
    assert store.get_task(store.create_task(request())).title is None
    assert (
        validate_task(
            TaskFields(title=" Fix ", instruction="Fix", repos=["o/r"], model="m")
        ).title
        == "Fix"
    )
    for title in (" ", "a" * 81):
        with pytest.raises(ValueError):
            validate_task(
                TaskFields(title=title, instruction="Fix", repos=["o/r"], model="m")
            )


def test_tasks_can_be_searched_and_filtered(store, path):
    def create(title, instruction, repo="owner/repo", schedule=None):
        return store.create_task(
            TaskDTO(
                title=title, instruction=instruction, repos=[repo], schedule=schedule
            )
        )

    def search(text="", status=None, scheduled=None):
        page = store.list_tasks(10, 0, text, [status] if status else None, scheduled)
        assert page["total"] == len(page["items"])
        return [task.id for task in page["items"]]

    failed = create("Login page", "Fix the 100% CPU bug")
    runs = RunStore(path)
    task_service(runs).finish_run(start_next_run(runs).id, RunStatus.FAILED, "broken")
    cancelled = create(None, "Update the LOGIN docs")
    store.cancel_task(cancelled)
    pending = create(None, "Add tests", "acme/shop")

    assert search() == [pending, cancelled, failed]
    assert search("login") == [cancelled, failed]
    assert search("ACME/") == [pending]
    # Not wildcards
    assert search("%") == search("100%") == [failed]
    assert search("_") == search("missing") == []
    assert search(status=TaskStatus.PENDING) == [pending]
    assert search(status=TaskStatus.SUCCESS) == []
    assert search("login", TaskStatus.CANCELLED) == [cancelled]

    page = store.list_tasks(1, 1, "login")
    assert ([task.id for task in page["items"]], page["total"]) == ([failed], 2)

    scheduled = create(None, "Check the login logs", schedule="0 9 * * *")
    assert search(scheduled=True) == [scheduled]
    assert search(scheduled=False) == [pending, cancelled, failed]
    assert search("login", scheduled=False) == [cancelled, failed]
    assert search("login", TaskStatus.SCHEDULED, True) == [scheduled]
    assert search("login", TaskStatus.FAILED, True) == []


def test_tasks_api_pages(client, tmp_path):
    assert client.get("/tasks").json() == {"items": [], "total": 0}
    path = tmp_path / "test.db"
    failed = make_task(path, TaskStatus.FAILED)
    make_task(path, TaskStatus.SUCCESS)
    assert client.get("/tasks").json()["total"] == 2
    assert client.get("/tasks?limit=5&offset=10").json()["items"] == []
    page = client.get("/tasks?search=%20fix%20&status=failed&scheduled=false").json()
    assert [task["id"] for task in page["items"]] == [failed]
    assert client.get("/tasks?status=unknown").status_code == 422
    assert client.get("/tasks?limit=0").status_code == 422
    assert client.get("/tasks?offset=-1").status_code == 422


def test_running_task_cannot_be_deleted_until_finished(store, path):
    runs = RunStore(path)
    task_id = store.create_task(request())
    run = start_next_run(runs)
    assert run
    assert not store.delete_task(task_id)
    task_service(runs).finish_run(run.id, RunStatus.SUCCESS, "done")
    assert store.delete_task(task_id)


def test_finished_tasks_can_be_retried(store, path):
    runs = RunStore(path)
    task_id = store.create_task(request())
    assert not store.retry_task(task_id)
    for status, can_retry in [
        (TaskStatus.FAILED, True),
        (TaskStatus.CANCELLED, True),
        (TaskStatus.SUCCESS, True),
    ]:
        run = start_next_run(runs)
        assert run
        assert not store.retry_task(task_id)
        task_service(runs).finish_run(run.id, status, "result")
        assert store.retry_task(task_id) == can_retry
        assert not store.retry_task(task_id)


@pytest.mark.parametrize("instruction", ["", " ", "\n\t"])
def test_blank_instructions_are_rejected(client, instruction):
    task = {"instruction": instruction, "system_prompt": "Be brief"}
    assert client.post("/tasks", json=task).status_code == 422
    assert client.get("/tasks").json()["total"] == 0
