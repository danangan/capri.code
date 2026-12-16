"""Constants for conftest.py and tests. A test can't import them from conftest, since
the name resolves to whichever conftest.py loaded first."""

from pathlib import Path
from unittest.mock import patch

from capri.core.config import Config
from capri.core.tasks.dto import RunDTO, RunStatus, TaskDTO, TaskStatus
from capri.core.tasks.run_store import RunStore
from capri.core.tasks.service import TaskService
from capri.core.tasks.task_store import TaskStore
from capri.core.worker import worker

DEFAULT_MODEL = "default-model"
API_TOKEN = "test-token"
# The installed app's, the dev app's, and CAPRI_DATA_DIR's if it is set
APP_DATA_DIRS = {
    *(Path.home() / name / "data" for name in (".capri", ".capri-dev")),
    Config().data_dir / "data",
}


def task_service(runs: RunStore) -> TaskService:
    """With the tasks of `runs`' database, as the worker uses."""
    return TaskService(TaskStore(runs._path), runs)


def start_next_run(runs: RunStore) -> RunDTO | None:
    return task_service(runs).start_next_run()


def worker_config(database_path: Path) -> Config:
    return Config(
        database_path=database_path,
        gh_author_name="test",
        gh_author_email="test@example.invalid",
        debug=False,
    )


def do_run(run: RunDTO, agent, service: TaskService):
    """With `agent` in place of the one the worker creates."""
    with patch.object(worker.Worker, "_create_agent", lambda self, run: agent):
        worker.Worker(service, worker_config(Path("unused.db"))).do_run(run)


def make_task(path: Path, status: TaskStatus = TaskStatus.PENDING) -> str:
    """A one-time task in the database at `path`, in `status`."""
    tasks, runs = TaskStore(path), RunStore(path)
    task_id = tasks.create_task(
        TaskDTO(instruction="Fix the bug", repos=["owner/repo"], model="model-a")
    )
    if status == TaskStatus.PENDING:
        return task_id
    service = task_service(runs)
    run = service.start_next_run()
    assert run and run.task_id == task_id, "another task was pending"
    if status == TaskStatus.CANCELLING:
        tasks.cancel_task(task_id)
    elif status != TaskStatus.RUNNING:
        service.finish_run(run.id, RunStatus(status), "result")
    assert tasks.get_task(task_id).status == status
    return task_id
