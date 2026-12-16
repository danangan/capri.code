import pytest
from shared import make_task

from capri.core.tasks.dto import TaskStatus


@pytest.mark.parametrize(
    "task_status", [TaskStatus.PENDING, TaskStatus.SUCCESS, TaskStatus.FAILED]
)
def test_delete_task(client, tmp_path, task_status):
    task_id = make_task(tmp_path / "test.db", task_status)
    response = client.delete(f"/tasks/{task_id}")
    assert response.status_code == 204
    assert response.content == b""
    assert client.get(f"/tasks/{task_id}").status_code == 404


def test_running_task_cannot_be_deleted(client, tmp_path):
    task_id = make_task(tmp_path / "test.db", TaskStatus.RUNNING)
    assert client.delete(f"/tasks/{task_id}").status_code == 409
    assert client.get(f"/tasks/{task_id}").status_code == 200


def test_deleting_a_missing_task_returns_404(client):
    assert client.delete("/tasks/id").status_code == 404
