import logging
import os
import signal
import sys
import time
from collections.abc import Callable
from threading import Thread

from sqlalchemy.exc import SQLAlchemyError

from ..agent.task import TaskAgent
from ..config import Config
from ..db.schema import needs_upgrade
from ..git.github import GitHubHelper
from ..integrations.registry import INTEGRATIONS
from ..integrations.service import IntegrationService
from ..integrations.store import InstanceStore
from ..sandbox.provider import create_sandbox_provider, discard_sandbox
from ..security.redaction import redact
from ..settings.store import open_cipher, open_user_config_store
from ..skills.store import SkillStore
from ..tasks.dto import RunDTO, RunStatus
from ..tasks.run_store import RunStore
from ..tasks.service import TaskService
from ..tasks.task_store import TaskStore
from ..variables.store import VariableStore
from .process_lock import process_lock

logger = logging.getLogger(__name__)

# How often it looks for due and pending tasks when it's idle
SCAN_SECONDS = 60
STOP_CHECK_SECONDS = 1


class Worker:
    """Does due and pending runs one at a time, in a thread. One worker at a time."""

    def __init__(
        self,
        task_service: TaskService,
        config: Config,
        discard_sandbox: Callable[[str], None] = discard_sandbox,
    ):
        self._task_service = task_service
        self._config = config
        self._discard_sandbox = discard_sandbox
        # A plain flag, since setting a threading.Event in a signal handler can deadlock
        self._stopping = False

    def start(self):
        """Returns once stopped. Ctrl-C lets the current run finish."""
        with process_lock(self._config.database_path.with_suffix(".worker.lock")):
            self._end_interrupted_runs()
            self._stopping = False
            signal.signal(signal.SIGINT, self._stop)
            runs = Thread(target=self._run_tasks)
            runs.start()
            logger.info("Worker ready")
            try:
                # The main thread only waits, since only it gets signals
                while not self._stopping and runs.is_alive():
                    time.sleep(STOP_CHECK_SECONDS)
            finally:
                self._stopping = True
                runs.join()

    def do_run(self, run: RunDTO):
        """Stops at the agent's next step if the run is cancelled or passes its timeout.
        A command or LLM call that's running finishes first."""
        deadline = time.monotonic() + run.timeout_minutes * 60
        stopped_by: RunStatus | None = None

        def is_stopping() -> bool:
            nonlocal stopped_by
            if time.monotonic() >= deadline:
                stopped_by = RunStatus.FAILED
            elif self._is_cancelling(run.id):
                stopped_by = RunStatus.CANCELLED
            return stopped_by is not None

        try:
            if not run.model:
                # Tasks saved before a model was required
                raise ValueError("Choose a model for this task, then run it again.")
            result = ""
            for log in self._create_agent(run).start(is_stopping):
                self._add_log(run.id, log)
                result = log["content"]
        except Exception as e:
            logger.exception("Run %s failed", run.id)
            status, result = RunStatus.FAILED, redact(str(e))
        else:
            status, result = RunStatus.SUCCESS, redact(result)
        if stopped_by == RunStatus.CANCELLED:
            status, result = RunStatus.CANCELLED, None
        elif stopped_by == RunStatus.FAILED:
            status = RunStatus.FAILED
            result = (
                f"Stopped after the {run.timeout_minutes:g}-minute timeout. You can"
                " change it in the task's advanced settings."
            )
        self._task_service.finish_run(run.id, status, result)

    def _create_agent(self, run: RunDTO) -> TaskAgent:
        """With the latest settings."""
        assert run.model
        config = self._config
        path = config.database_path
        user_config_store = open_user_config_store(path)
        integration_service = IntegrationService(
            INTEGRATIONS, InstanceStore(path), VariableStore(path, open_cipher(path))
        )
        return TaskAgent(
            # Not the task's ID, since each run needs an empty folder and its own VM
            run.id,
            run.model,
            run.repos,
            run.instruction,
            llm_config=user_config_store.get_llm(),
            context_window=config.llm_context_window,
            git_helper=GitHubHelper(
                user_config_store.get_github,
                config.gh_author_name,
                config.gh_author_email,
            ),
            sandbox_provider=create_sandbox_provider(user_config_store),
            system_prompt=run.system_prompt,
            debug_mode=config.debug,
            integration_tools=integration_service.create_tools(),
            skills=SkillStore(path).list_enabled(),
        )

    def _stop(self, *_):
        self._stopping = True

    def _end_interrupted_runs(self):
        # Their sandboxes are deleted before they're marked as ended. Otherwise, if this
        # worker stops in between, the next one wouldn't know about them.
        for id in self._task_service.list_unfinished_runs():
            logger.warning("Run %s was interrupted", id)
            try:
                self._discard_sandbox(id)
            except Exception:
                logger.exception("Failed to delete the sandbox of run %s", id)
        # Not retried, since a task may already have pushed a branch or opened a PR
        self._task_service.end_interrupted_runs(
            "The worker stopped before this run finished"
        )

    def _run_tasks(self):
        while not self._stopping:
            try:
                run = self._task_service.start_next_run()
            except Exception:
                # Otherwise, this thread would stop and no task would run again
                logger.exception("Could not start the next run")
                run = None
            if run:
                self.do_run(run)
                continue
            next_scan = time.monotonic() + SCAN_SECONDS
            while not self._stopping and time.monotonic() < next_scan:
                time.sleep(STOP_CHECK_SECONDS)

    def _is_cancelling(self, run_id: str) -> bool:
        try:
            return self._task_service.is_cancelling(run_id)
        except SQLAlchemyError:
            logger.exception("Could not check if run %s was cancelled", run_id)
            return False

    def _add_log(self, run_id: str, log: dict):
        try:
            self._task_service.add_log(run_id, log)
        except Exception:
            # Logs are only for investigation, so they shouldn't fail the run
            logger.exception("Could not save a log of run %s", run_id)


def _kill_group(*_):
    """Interrupts any run, and kills its commands, which could otherwise create a VM
    after the next worker has cleaned up. The next worker deletes its VM and marks it as
    failed. Its process group is its own, or launchd's job, with uv or PyInstaller's
    launcher."""
    os.killpg(os.getpgrp(), signal.SIGKILL)


def run():
    signal.signal(signal.SIGTERM, _kill_group)

    config = Config()
    logging.basicConfig(level=logging.DEBUG if config.debug else logging.INFO)

    if needs_upgrade(config.database_path):
        sys.exit("The database is from an older version. Run `main db migrate` first.")

    path = config.database_path
    Worker(TaskService(TaskStore(path), RunStore(path)), config).start()
