import logging
import os
import signal
import sys
import time
from collections.abc import Callable
from threading import Event, Lock, Thread

from sqlalchemy.exc import SQLAlchemyError

from ..agent.task import TaskAgent
from ..agent.usage import TokenUsage
from ..agent_secret.service import AgentSecretService
from ..agent_secret.store import AgentSecretStore
from ..api_integration.service import ApiIntegrationService
from ..api_integration.store import ApiIntegrationStore
from ..config import Config
from ..db.schema import needs_upgrade
from ..git.github import GitHubHelper
from ..llm import ContextWindowResolver, load_endpoint
from ..sandbox.provider import create_sandbox_provider, stop_sandbox
from ..security.redaction import redact
from ..settings.dto import MIN_CONCURRENT_RUNS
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
NO_MODEL = "Choose a model for this task, then run it again"


class Worker:
    """Does due and pending runs at the same time, up to the user's limit, each in a
    thread. One worker at a time."""

    def __init__(
        self,
        task_service: TaskService,
        config: Config,
        stop_sandbox: Callable[[str], None] = stop_sandbox,
    ):
        self._task_service = task_service
        self._config = config
        # Stops a run's VM while keeping it, for a run that will continue
        self._stop_sandbox = stop_sandbox
        # A plain flag, since setting a threading.Event in a signal handler can deadlock
        self._stopping = False
        self._current: set[str] = set()
        self._current_lock = Lock()
        # Set when a run ends, so another one can start at once
        self._ended = Event()

    def max_concurrent_runs(self) -> int:
        """How many runs the worker does at once, from the latest settings."""
        try:
            store = open_user_config_store(self._config.database_path)
            return store.get().worker.max_concurrent_runs
        except Exception:
            logger.warning(
                "Could not read the run limit, so the worker does one run at a time",
                exc_info=True,
            )
            return MIN_CONCURRENT_RUNS

    def running(self) -> int:
        with self._current_lock:
            return len(self._current)

    def start(self):
        """Returns once stopped. Ctrl-C lets the runs in progress finish. SIGTERM
        interrupts them, and they continue when a worker starts again."""
        self._stopping = False
        signal.signal(signal.SIGINT, self._stop)
        signal.signal(signal.SIGTERM, self._terminate)
        lock = self._config.database_path.with_suffix(".worker.lock")
        with process_lock(lock, lambda: self._stopping) as acquired:
            # Or it stopped while it waited for the lock, or recovered the runs
            if not acquired or self._stopping:
                return
            self._recover_runs()
            if self._stopping:
                return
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

    def stop(self):
        """Ends the worker after the runs in progress, so they finish instead of being
        interrupted. Ctrl-C does the same."""
        self._stopping = True

    def do_run(self, run: RunDTO):
        """Stops at the agent's next step if the run is cancelled or passes its timeout.
        A command or LLM call that's running finishes first. A continued run gets its
        whole timeout again."""
        self._track(run.id)
        try:
            self._do_run(run)
        finally:
            self._untrack(run.id)

    def _track(self, run_id: str):
        """Before the run does anything, so the next scan counts it, and SIGTERM
        interrupts it."""
        with self._current_lock:
            self._current.add(run_id)

    def _untrack(self, run_id: str):
        with self._current_lock:
            self._current.discard(run_id)
        # So _run_tasks starts another run at once, instead of at its next scan
        self._ended.set()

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

        agent: TaskAgent | None = None
        saved = TokenUsage()

        def save_usage():
            nonlocal saved
            if agent is not None:
                saved = self._save_usage(run.id, agent, saved)

        def save_history(history: list[dict]):
            self._save_history(run.id, history)
            save_usage()

        result: str | None
        try:
            if not run.model:
                # Tasks saved before a model was required
                raise ValueError(NO_MODEL)
            result = ""
            agent = self._create_agent(run)
            for log in agent.start(is_stopping, save_history):
                self._add_log(run.id, log)
                if isinstance(log.get("content"), str):
                    result = log["content"]
        except Exception as e:
            logger.warning(
                "Run %s of task %s failed", run.id, run.task_id, exc_info=True
            )
            status, result = RunStatus.FAILED, redact(str(e))
        else:
            status, result = RunStatus.SUCCESS, redact(result)
        finally:
            # Such as a model call that failed after the last step
            save_usage()
        if stopped_by == RunStatus.CANCELLED:
            status, result = RunStatus.CANCELLED, None
        elif stopped_by == RunStatus.FAILED:
            status = RunStatus.FAILED
            result = (
                f"Stopped after the {run.timeout_minutes:g}-minute timeout. You can"
                " change it in the task's advanced settings."
            )
        try:
            self._task_service.finish_run(run.id, status, result)
        except Exception:
            logger.exception("Could not finish run %s", run.id)

    def _create_agent(self, run: RunDTO) -> TaskAgent:
        """With the latest settings."""
        if not run.model:
            raise ValueError(NO_MODEL)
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
        """Marks the runs in progress as interrupted, then kills this process group.
        backend-go cancels them instead, but a thread can't be cancelled during a model
        call. Killing also ends the runs' commands, which could otherwise create a VM
        after the next worker has recovered. The next worker stops their VMs and
        continues them. Its process group is its own, or launchd's job, with uv or
        PyInstaller's launcher."""
        with self._current_lock:
            run_ids = list(self._current)
        for run_id in run_ids:
            try:
                self._task_service.interrupt_run(run_id)
            except Exception:
                # The next worker finds it running, and marks it then
                logger.exception("Could not mark run %s as interrupted", run_id)
        self._stopping = True
        os.killpg(os.getpgrp(), signal.SIGKILL)

    def _recover_runs(self):
        # Their sandboxes are stopped before they continue or end, keeping their files
        # for the run to continue with. The cleanup worker deletes them if it doesn't.
        for id in self._task_service.list_unfinished_runs():
            if self._stopping:
                return
            logger.info("Run %s was interrupted", id)
            try:
                self._stop_sandbox(id)
            except Exception:
                logger.exception("Failed to stop the sandbox of run %s", id)
        self._task_service.recover_runs(self._config.max_interruptions)

    def _run_tasks(self):
        """Starts runs until the limit, then another as each one ends. Returns once the
        runs in progress have, when the worker is stopping, so none is left half done."""
        threads: list[Thread] = []
        try:
            while not self._stopping:
                threads = [thread for thread in threads if thread.is_alive()]
                if self.running() >= self.max_concurrent_runs():
                    # A run ends, freeing a slot, or the scan looks again for a new task
                    self._wait(SCAN_SECONDS)
                    continue
                try:
                    run = self._task_service.start_next_run()
                except Exception:
                    # Otherwise, this thread would stop and no task would run again
                    logger.exception("Could not start the next run")
                    run = None
                if run is None:
                    # A new task waits for the next scan, or for a run to end
                    self._wait(SCAN_SECONDS)
                    continue
                self._track(run.id)
                thread = Thread(target=self._run_tracked, args=(run,))
                thread.start()
                threads.append(thread)
        finally:
            for thread in threads:
                thread.join()

    def _run_tracked(self, run: RunDTO):
        try:
            self._do_run(run)
        finally:
            self._untrack(run.id)

    def _wait(self, seconds: float):
        """For seconds, the worker stopping, or a run to end."""
        until = time.monotonic() + seconds
        while not self._stopping:
            left = until - time.monotonic()
            if left <= 0:
                return
            if self._ended.wait(min(left, STOP_CHECK_SECONDS)):
                self._ended.clear()
                return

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

    def _save_usage(
        self, run_id: str, agent: TaskAgent, saved: TokenUsage
    ) -> TokenUsage:
        """Adds what the agent used since `saved`, so a continued run adds to it.
        Returns what's saved now."""
        current = agent.tokens()
        used = current.since(saved)
        if (
            not used.input_tokens
            and not used.output_tokens
            and used.context_tokens == saved.context_tokens
        ):
            return saved
        try:
            self._task_service.add_usage(
                run_id, used.input_tokens, used.output_tokens, used.context_tokens
            )
        except Exception:
            # Only for display, so it shouldn't fail the run
            logger.exception("Could not save the token usage of run %s", run_id)
            return saved
        return current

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
