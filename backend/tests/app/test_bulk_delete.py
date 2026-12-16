import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from shared import make_task, start_next_run, task_service

from capri.core.api.router import create_task_router
from capri.core.tasks.dto import TaskDTO, TaskStatus
from capri.core.tasks.run_store import RunStore
from capri.core.tasks.service import TaskService
from capri.core.tasks.task_store import TaskStore


def test_running_tasks_are_kept(tmp_path):
    tasks, runs = TaskStore(tmp_path / "test.db"), RunStore(tmp_path / "test.db")
    request = TaskDTO(instruction="Fix", repos=["owner/repo"])
    running, pending, other = [tasks.create_task(request) for _ in range(3)]
    run = start_next_run(runs)
    assert run and run.task_id == running

    app = FastAPI()
    app.include_router(create_task_router(TaskService(tasks, runs)))
    ids = [pending, running, "missing", pending]
    response = TestClient(app).post("/tasks/bulk-delete", json={"ids": ids})
    assert response.json() == {"kept": [running]}
    assert {t.id for t in tasks.list_tasks(10)["items"]} == {running, other}
    assert task_service(runs).get_run(run.id)


def test_chats_api(client, chat_store):
    first, second, other = [
        chat_store.create_chat(message, [], "main", "model-a")
        for message in ("one", "two", "three")
    ]
    ids = [first, second, "missing"]
    response = client.post("/chats/bulk-delete", json={"ids": ids})
    assert (response.status_code, response.json()) == (200, {"kept": []})
    assert {c["id"] for c in chat_store.list_chats(10)["items"]} == {other}


def test_tasks_api(client, task_store, tmp_path):
    done = make_task(tmp_path / "test.db", TaskStatus.SUCCESS)
    busy = make_task(tmp_path / "test.db", TaskStatus.RUNNING)
    response = client.post("/tasks/bulk-delete", json={"ids": [done, busy, "x"]})
    assert (response.status_code, response.json()) == (200, {"kept": [busy]})
    assert [task.id for task in task_store.list_tasks(10)["items"]] == [busy]


@pytest.mark.parametrize("path", ["/tasks", "/chats"])
def test_number_of_ids_is_limited(client, path):
    for ids in ([], ["x"] * 101):
        response = client.post(f"{path}/bulk-delete", json={"ids": ids})
        assert response.status_code == 422
