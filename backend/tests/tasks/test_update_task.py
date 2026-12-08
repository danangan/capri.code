import pytest
from shared import start_next_run, task_service

from loom_code.core.api.router.tasks import Task as TaskRequest
from loom_code.core.db.orm import to_text
from loom_code.core.tasks.dto import RunStatus, TaskDTO, TaskStatus
from loom_code.core.tasks.run_store import RunStore
from loom_code.core.tasks.schedule import next_run
from loom_code.core.tasks.task_store import TaskStore

ORIGINAL = TaskDTO(
    title="Old title",
    instruction="Fix the bug",
    repos=["owner/repo"],
    model="model-a",
)

EDIT = {
    "title": "New title",
    "instruction": "Add tests",
    "system_prompt": "Be brief",
    "repos": ["acme/shop", "acme/api"],
    "model": "model-b",
    "schedule": "0 9 15 * *",
    "timezone": "Asia/Tokyo",
}


@pytest.fixture
def path(tmp_path):
    return tmp_path / "tasks.db"


@pytest.fixture
def store(path):
    return TaskStore(path)


def update(store, task_id, **body):
    assert store.update_task(task_id, TaskDTO(**body))
    return store.get_task(task_id)


def test_every_field_is_replaced(store):
    task_id = store.create_task(ORIGINAL)
    task = update(store, task_id, **EDIT)
    assert {name: task[name] for name in EDIT} == EDIT
    assert task["repo"] == "acme/shop"
    assert task["next_run_at"] == to_text(next_run("0 9 15 * *", "Asia/Tokyo"))
    assert task["updated_at"] > task["created_at"]


def test_optional_fields_can_be_cleared(store):
    task_id = store.create_task(TaskDTO(**(EDIT)))
    task = update(store, task_id, instruction="Fix it")
    assert (
        task
        | {
            "title": None,
            "system_prompt": None,
            "repo": None,
            "repos": [],
            "schedule": None,
            "timezone": None,
            "next_run_at": None,
        }
        == task
    )


def test_changing_the_schedule_changes_the_next_run(store):
    task_id = store.create_task(ORIGINAL)
    assert store.get_task(task_id)["next_run_at"] is None
    task = update(store, task_id, **EDIT | {"schedule": "0 9 * * 1"})
    assert task["next_run_at"] == to_text(next_run("0 9 * * 1", "Asia/Tokyo"))
    task = update(store, task_id, **EDIT | {"timezone": "UTC"})
    assert task["next_run_at"] == to_text(next_run("0 9 15 * *", "UTC"))


def test_updating_does_not_queue_a_run(store, path):
    task_id = store.create_task(TaskDTO(**(EDIT)))
    update(store, task_id, instruction="Add tests", repos=["owner/repo"])
    assert store.get_task(task_id)["status"] == TaskStatus.CANCELLED
    assert start_next_run(RunStore(path)) is None


def test_a_run_in_progress_keeps_what_it_started_with(store, path):
    runs = RunStore(path)
    task_id = store.create_task(ORIGINAL)
    run = start_next_run(runs)
    task = update(store, task_id, **EDIT)
    assert task["status"] == TaskStatus.RUNNING
    assert (run.instruction, run.repos, run.system_prompt) == (
        "Fix the bug",
        ["owner/repo"],
        None,
    )

    task_service(runs).finish_run(run.id, RunStatus.SUCCESS, "done")
    task = store.get_task(task_id)
    assert task["next_run_at"] == to_text(next_run("0 9 15 * *", "Asia/Tokyo"))
    assert store.retry_task(task_id)
    run = start_next_run(runs)
    assert (run.instruction, run.repos, run.model) == (
        "Add tests",
        ["acme/shop", "acme/api"],
        "model-b",
    )
    assert run.system_prompt == "Be brief"


def test_updating_a_missing_task(store):
    assert not store.update_task("missing", ORIGINAL)


def test_the_api_replaces_the_task(client, task_store):
    task_store.statuses["task-id"] = TaskStatus.RUNNING
    response = client.patch("/tasks/task-id", json=EDIT)
    assert response.status_code == 200
    assert response.json() == {"id": "task-id", "status": "running", "disabled": False}
    assert task_store.updates["task-id"] == TaskDTO(**(EDIT))


def test_an_update_needs_a_model(client, task_store):
    task_store.statuses["task-id"] = TaskStatus.SUCCESS
    assert (
        client.patch("/tasks/task-id", json={"instruction": "Fix"}).status_code == 422
    )
    assert task_store.updates == {}


@pytest.mark.parametrize("system_prompt", [None, "Be brief"])
def test_repositories_are_optional_as_when_creating(client, task_store, system_prompt):
    task_store.statuses["task-id"] = TaskStatus.SUCCESS
    body = {"instruction": "Fix", "system_prompt": system_prompt, "model": "m"}
    assert client.patch("/tasks/task-id", json=body).status_code == 200
    assert task_store.updates["task-id"].repos == []


@pytest.mark.parametrize(
    "change",
    [
        {"instruction": " "},
        {"title": "a" * 81},
        {"title": " "},
        {"system_prompt": " "},
        {"model": ""},
        {"repos": ["not a repo"]},
        {"schedule": "* * * * *"},
        {"timezone": "Mars/Base"},
    ],
)
def test_invalid_updates_are_rejected(client, task_store, change):
    task_store.statuses["task-id"] = TaskStatus.SUCCESS
    assert client.patch("/tasks/task-id", json=EDIT | change).status_code == 422
    assert task_store.updates == {}


def test_updating_a_missing_task_returns_404(client):
    assert client.patch("/tasks/missing", json=EDIT).status_code == 404


def test_the_timeout_defaults_to_15_minutes_and_runs_carry_it(path, store):
    task_id = store.create_task(ORIGINAL)
    assert store.get_task(task_id)["timeout_minutes"] == 15
    update(store, task_id, instruction="Fix the bug", timeout_minutes=90)
    assert store.get_task(task_id)["timeout_minutes"] == 90
    run = start_next_run(RunStore(path))
    assert run.timeout_minutes == 90


@pytest.mark.parametrize("minutes", [0, -1, 721])
def test_the_timeout_must_be_1_to_720_minutes(minutes):
    with pytest.raises(ValueError):
        TaskRequest(instruction="Fix", model="m", timeout_minutes=minutes)
