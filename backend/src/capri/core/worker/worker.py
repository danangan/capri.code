import logging
import os
import signal
import sys
import time
from collections.abc import Callable
from threading import Thread

from sqlalchemy.exc import SQLAlchemyError

from ..agent.task import TaskAgent
from ..agent_secret.service import AgentSecretService
from ..agent_secret.store import AgentSecretStore
from ..api_integration.service import ApiIntegrationService
from ..api_integration.store import ApiIntegrationStore
from ..config import Config
from ..db.schema import needs_upgrade
from ..git.github import GitHubHelper
from ..llm import ContextWindowResolver, load_endpoint
from ..sandbox.provider import create_sandbox_provider, discard_sandbox
from ..security.redaction import redact
from ..settings.store import open_cipher, open_user_config_store
from ..skills.store import SkillStore
from ..tasks.dto import RunDTO, RunStatus
from ..tasks.run_context import RunContextTools
from ..tasks.run_store import RunStore
from ..tasks.service import TaskService
from ..tasks.task_discovery import TaskDiscoveryTools
from ..tasks.task_store import TaskStore
from .process_lock import process_lock

logger = logging.getLogger(__name__)

# How often it looks for due and pending tasks when it's idle
SCAN_SECONDS = 60
STOP_CHECK_SECONDS = 1
# More than this, and the run fails instead of continuing, such as one that makes the
# worker crash
MAX_INTERRUPTIONS = 3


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
        self._current_run: str | None = None

    def start(self):
        """Returns once stopped. Ctrl-C lets the current run finish. SIGTERM interrupts
        it, and it continues when a worker starts again."""
        with process_lock(self._config.database_path.with_suffix(".worker.lock")):
            self._recover_runs()
            self._stopping = False
            signal.signal(signal.SIGINT, self._stop)
            signal.signal(signal.SIGTERM, self._terminate)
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
        A command or LLM call that's running finishes first. A continued run gets its
        whole timeout again."""
        self._current_run = run.id
        try:
            self._do_run(run)
        finally:
            self._current_run = None

    def _do_run(self, run: RunDTO):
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
            agent = self._create_agent(run)
            for log in agent.start(
                is_stopping, lambda h: self._save_history(run.id, h)
            ):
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
        api_integrations = ApiIntegrationService(
            ApiIntegrationStore(path, open_cipher(path))
        ).list_for_agent()
        endpoint = load_endpoint(path)
        secrets = AgentSecretService(AgentSecretStore(path, open_cipher(path)))
        return TaskAgent(
            run.task_id,
            # The run's ID is the sandbox's, since each run needs an empty folder and
            # its own VM
            run.id,
            run.model,
            run.repos,
            run.instruction,
            endpoint=endpoint,
            context_window=ContextWindowResolver(
                lambda: endpoint,
                lambda: user_config_store.get().agent.context_windows,
            ).get(run.model),
            git_helper=GitHubHelper(
                user_config_store.get_github,
                config.gh_author_name,
                config.gh_author_email,
            ),
            sandbox_provider=create_sandbox_provider(user_config_store),
            system_prompt=run.system_prompt,
            debug_mode=config.debug,
            api_integrations=api_integrations,
            skills=SkillStore(path).list_skills(),
            history=run.history,
            secrets=secrets.environment(),
            secret_metas=secrets.metas(),
            signature_ids=user_config_store.signature_ids(),
            run_tools=RunContextTools(self._task_service, run.id),
            discovery=TaskDiscoveryTools(self._task_service),
        )

    def _stop(self, *_):
        self._stopping = True

    def _terminate(self, *_):
        """Marks the current run as interrupted, then kills this process group. That
        also kills the run's commands, which could otherwise create a VM after the next
        worker has cleaned up. The next worker deletes its VM and continues it. Its
        process group is its own, or launchd's job, with uv or PyInstaller's
        launcher."""
        if run_id := self._current_run:
            try:
                self._task_service.interrupt_run(run_id)
            except Exception:
                # The next worker finds it running, and marks it then
                logger.exception("Could not mark run %s as interrupted", run_id)
        os.killpg(os.getpgrp(), signal.SIGKILL)

    def _recover_runs(self):
        # Their sandboxes are deleted before they continue or end. Otherwise, if this
        # worker stops in between, the next one wouldn't know about them.
        for id in self._task_service.list_unfinished_runs():
            logger.warning("Run %s was interrupted", id)
            try:
                self._discard_sandbox(id)
            except Exception:
                logger.exception("Failed to delete the sandbox of run %s", id)
        self._task_service.recover_runs(MAX_INTERRUPTIONS)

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

    def _save_history(self, run_id: str, history: list[dict]):
        try:
            self._task_service.save_history(run_id, history)
        except Exception:
            # Only needed if it's interrupted, so it shouldn't fail the run
            logger.exception("Could not save the messages of run %s", run_id)

    def _add_log(self, run_id: str, log: dict):
        try:
            self._task_service.add_log(run_id, log)
        except Exception:
            # Logs are only for investigation, so they shouldn't fail the run
            logger.exception("Could not save a log of run %s", run_id)


def _kill_group(*_):
    """Until the worker starts. See Worker._terminate."""
    os.killpg(os.getpgrp(), signal.SIGKILL)


def run():
    signal.signal(signal.SIGTERM, _kill_group)

    config = Config()
    logging.basicConfig(level=logging.DEBUG if config.debug else logging.INFO)

    if needs_upgrade(config.database_path):
        sys.exit("The database is from an older version. Run `main db migrate` first.")

    path = config.database_path
    Worker(TaskService(TaskStore(path), RunStore(path)), config).start()
