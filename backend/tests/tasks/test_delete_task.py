import pytest

from loom_code.core.tasks.dto import TaskStatus


@pytest.mark.parametrize(
    "task_status", [TaskStatus.PENDING, TaskStatus.SUCCESS, TaskStatus.FAILED]
)
def test_delete_task(client, task_store, task_status):
    task_store.statuses["id"] = task_status
    response = client.delete("/tasks/id")
    assert response.status_code == 204
    assert response.content == b""
    assert client.get("/tasks/id").status_code == 404


def test_running_task_cannot_be_deleted(client, task_store):
    task_store.statuses["id"] = TaskStatus.RUNNING
    assert client.delete("/tasks/id").status_code == 409
    assert client.get("/tasks/id").status_code == 200


def test_deleting_a_missing_task_returns_404(client):
    assert client.delete("/tasks/id").status_code == 404
