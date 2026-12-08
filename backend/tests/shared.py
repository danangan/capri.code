"""Constants for conftest.py and tests. A test can't import them from conftest, since
the name resolves to whichever conftest.py loaded first."""

from pathlib import Path
from unittest.mock import patch

from loom_code.core.config import Config
from loom_code.core.tasks.dto import RunDTO
from loom_code.core.tasks.run_store import RunStore
from loom_code.core.tasks.service import TaskService
from loom_code.core.tasks.task_store import TaskStore
from loom_code.core.worker import worker

DEFAULT_MODEL = "default-model"
API_TOKEN = "test-token"
APP_DATA_DIR = Config.model_fields["database_path"].default.parent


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
