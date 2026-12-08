import pytest

from loom_code.core.tasks.dto import TaskStatus


def test_retry_failed_task(client, task_store):
    task_store.statuses["id"] = TaskStatus.FAILED
    assert client.post("/tasks/id/retry").status_code == 202
    assert client.get("/tasks/id").json()["status"] == TaskStatus.PENDING


@pytest.mark.parametrize(
    "task_status", [TaskStatus.PENDING, TaskStatus.RUNNING, TaskStatus.CANCELLING]
)
def test_unfinished_tasks_cannot_be_retried(client, task_store, task_status):
    task_store.statuses["id"] = task_status
    assert client.post("/tasks/id/retry").status_code == 409
    assert client.get("/tasks/id").json()["status"] == task_status


def test_successful_task_can_be_rerun(client, task_store):
    task_store.statuses["id"] = TaskStatus.SUCCESS
    assert client.post("/tasks/id/retry").status_code == 202
    assert client.get("/tasks/id").json()["status"] == TaskStatus.PENDING


def test_retrying_a_missing_task_returns_404(client):
    assert client.post("/tasks/id/retry").status_code == 404
