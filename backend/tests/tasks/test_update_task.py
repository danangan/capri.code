import pytest
from shared import make_task, start_next_run, task_service

from capri.core.db.orm import to_text
from capri.core.tasks.dto import RunStatus, TaskDTO, TaskStatus
from capri.core.tasks.run_store import RunStore
from capri.core.tasks.schedule import next_run
from capri.core.tasks.task_fields import TaskFields, validate_task
from capri.core.tasks.task_store import TaskStore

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
    "schedule": "0 9 * * *",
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
    assert {name: getattr(task, name) for name in EDIT} == EDIT
    assert task.repo == "acme/shop"
    assert task.next_run_at == to_text(next_run("0 9 * * *", "Asia/Tokyo"))
    assert task.updated_at > task.created_at


def test_optional_fields_can_be_cleared(store):
    task_id = store.create_task(TaskDTO(**(EDIT)))
    task = update(store, task_id, instruction="Fix it")
    cleared = ("title", "system_prompt", "repo", "schedule", "timezone", "next_run_at")
    assert all(getattr(task, name) is None for name in cleared)
    assert task.repos == []


def test_changing_the_schedule_changes_the_next_run(store):
    task_id = store.create_task(ORIGINAL)
    assert store.get_task(task_id).next_run_at is None
    task = update(store, task_id, **EDIT | {"schedule": "0 9 * * 1"})
    assert task.next_run_at == to_text(next_run("0 9 * * 1", "Asia/Tokyo"))
    task = update(store, task_id, **EDIT | {"timezone": "UTC"})
    assert task.next_run_at == to_text(next_run("0 9 * * *", "UTC"))


def test_updating_does_not_queue_a_run(store, path):
    task_id = make_task(path, TaskStatus.SUCCESS)
    update(store, task_id, instruction="Add tests", repos=["owner/repo"])
    assert store.get_task(task_id).status == TaskStatus.SUCCESS
    assert start_next_run(RunStore(path)) is None


def test_a_run_in_progress_keeps_what_it_started_with(store, path):
    runs = RunStore(path)
    task_id = store.create_task(ORIGINAL)
    run = start_next_run(runs)
    task = update(store, task_id, **EDIT)
    assert task.status == TaskStatus.RUNNING
    assert (run.instruction, run.repos, run.system_prompt) == (
        "Fix the bug",
        ["owner/repo"],
        None,
    )

    task_service(runs).finish_run(run.id, RunStatus.SUCCESS, "done")
    task = store.get_task(task_id)
    assert task.next_run_at == to_text(next_run("0 9 * * *", "Asia/Tokyo"))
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


def api_task(tmp_path, status=TaskStatus.SUCCESS):
    return make_task(tmp_path / "test.db", status)


def test_the_api_replaces_the_task(client, task_store, tmp_path):
    task_id = api_task(tmp_path, TaskStatus.RUNNING)
    response = client.patch(f"/tasks/{task_id}", json=EDIT)
    assert response.status_code == 200
    body = response.json()
    assert (body["id"], body["status"], body["disabled"]) == (task_id, "running", False)
    task = task_store.get_task(task_id)
    assert (task.title, task.repos, task.model) == (
        EDIT["title"],
        EDIT["repos"],
        EDIT["model"],
    )


def test_an_update_needs_a_model(client, task_store, tmp_path):
    task_id = api_task(tmp_path)
    response = client.patch(f"/tasks/{task_id}", json={"instruction": "Fix"})
    assert response.status_code == 422
    assert task_store.get_task(task_id).model == "model-a"


@pytest.mark.parametrize("system_prompt", [None, "Be brief"])
def test_repositories_are_optional_as_when_creating(
    client, task_store, tmp_path, system_prompt
):
    task_id = api_task(tmp_path)
    body = {"instruction": "Fix", "system_prompt": system_prompt, "model": "m"}
    assert client.patch(f"/tasks/{task_id}", json=body).status_code == 200
    assert task_store.get_task(task_id).repos == []


@pytest.mark.parametrize(
    "change",
    [
        {"instruction": " "},
        {"title": "a" * 81},
        {"title": " "},
        {"system_prompt": " "},
        {"model": ""},
        {"repos": ["not a repo"]},
        {"schedule": "*/60 * * * *"},
        {"timezone": "Mars/Base"},
    ],
)
def test_invalid_updates_are_rejected(client, task_store, tmp_path, change):
    task_id = api_task(tmp_path)
    before = task_store.get_task(task_id)
    assert client.patch(f"/tasks/{task_id}", json=EDIT | change).status_code == 422
    assert task_store.get_task(task_id) == before


def test_updating_a_missing_task_returns_404(client):
    assert client.patch("/tasks/missing", json=EDIT).status_code == 404


def test_the_timeout_defaults_to_15_minutes_and_runs_carry_it(path, store):
    task_id = store.create_task(ORIGINAL)
    assert store.get_task(task_id).timeout_minutes == 15
    update(store, task_id, instruction="Fix the bug", timeout_minutes=90)
    assert store.get_task(task_id).timeout_minutes == 90
    run = start_next_run(RunStore(path))
    assert run.timeout_minutes == 90


@pytest.mark.parametrize("minutes", [0, -1, 721])
def test_the_timeout_must_be_1_to_720_minutes(minutes):
    with pytest.raises(ValueError):
        validate_task(TaskFields(instruction="Fix", model="m", timeout_minutes=minutes))
