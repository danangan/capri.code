import pytest
from shared import make_task

from capri.core.tasks.dto import TaskStatus


@pytest.mark.parametrize("finished", [TaskStatus.FAILED, TaskStatus.SUCCESS])
def test_a_finished_task_can_be_rerun(client, tmp_path, finished):
    task_id = make_task(tmp_path / "test.db", finished)
    assert client.post(f"/tasks/{task_id}/retry").status_code == 202
    assert client.get(f"/tasks/{task_id}").json()["status"] == TaskStatus.PENDING


@pytest.mark.parametrize(
    "task_status", [TaskStatus.PENDING, TaskStatus.RUNNING, TaskStatus.CANCELLING]
)
def test_unfinished_tasks_cannot_be_retried(client, tmp_path, task_status):
    task_id = make_task(tmp_path / "test.db", task_status)
    response = client.post(f"/tasks/{task_id}/retry")
    assert response.json() == {"detail": "Only a finished task can be rerun"}
    assert response.status_code == 409
    assert client.get(f"/tasks/{task_id}").json()["status"] == task_status


def test_retrying_a_missing_task_returns_404(client):
    response = client.post("/tasks/id/retry")
    assert (response.status_code, response.json()) == (
        404,
        {"detail": "Task not found"},
    )
