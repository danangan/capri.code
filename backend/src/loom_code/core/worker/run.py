import logging
import os
import signal
import sys
import time
from collections.abc import Callable
from pathlib import Path
from threading import Thread

from sqlalchemy.exc import SQLAlchemyError

from ..agent.task import TaskAgent
from ..agent.task import create as create_agent
from ..config import Config
from ..db.schema import needs_upgrade
from ..process_lock import process_lock
from ..sandbox.provider import discard_sandbox
from ..security.redaction import redact
from ..tasks.dto import RunInput, RunStatus
from ..tasks.run_store import RunStore

logger = logging.getLogger(__name__)

# How often it looks for due and pending tasks when it's idle
SCAN_SECONDS = 60
STOP_CHECK_SECONDS = 1


def _is_cancelling(run_id: str, run_store: RunStore) -> bool:
    try:
        return run_store.is_cancelling(run_id)
    except SQLAlchemyError:
        logger.exception("Could not check if run %s was cancelled", run_id)
        return False


def do_run(run: RunInput, agent: TaskAgent, run_store: RunStore):
    """Stops at the agent's next step if the run is cancelled or passes its timeout. A
    command or LLM call that's running finishes first."""
    deadline = time.monotonic() + run.timeout_minutes * 60
    stopped_by: RunStatus | None = None

    def is_stopping() -> bool:
        nonlocal stopped_by
        if time.monotonic() >= deadline:
            stopped_by = RunStatus.FAILED
        elif _is_cancelling(run.id, run_store):
            stopped_by = RunStatus.CANCELLED
        return stopped_by is not None

    def on_log(log: dict):
        try:
            run_store.add_log(run.id, log)
        except Exception:
            # Logs are only for investigation, so they shouldn't fail the run
            logger.exception("Could not save a log of run %s", run.id)

    try:
        result = agent.start_task(
            # Not the task's ID, since each run needs an empty folder and its own VM
            run.id,
            run.instruction,
            run.repo,
            lambda: run_store.get_task_model(run.task_id),
            repos=run.repos,
            system_prompt=run.system_prompt,
            on_log=on_log,
            is_stopping=is_stopping,
        )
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
            f"Stopped after the {run.timeout_minutes:g}-minute timeout. You can change"
            " it in the task's advanced settings."
        )
    run_store.finish_run(run.id, status, result)


def run_tasks(
    run_store: RunStore,
    execute_run: Callable[[RunInput], None],
    is_stopping: Callable[[], bool],
):
    """Does due and pending runs one at a time until is_stopping."""
    while not is_stopping():
        try:
            run = run_store.start_next_run()
        except Exception:
            # Otherwise, this thread would stop and no task would run again
            logger.exception("Could not start the next run")
            run = None
        if run:
            execute_run(run)
            continue
        next_scan = time.monotonic() + SCAN_SECONDS
        while not is_stopping() and time.monotonic() < next_scan:
            time.sleep(STOP_CHECK_SECONDS)


def _kill_group(*_):
    """Interrupts any run, and kills its commands, which could otherwise create a VM
    after the next worker has cleaned up. The next worker deletes its VM and marks it as
    failed. Its process group is its own, or launchd's job, with uv or PyInstaller's
    launcher."""
    os.killpg(os.getpgrp(), signal.SIGKILL)


def run_worker(
    lock_path: Path,
    run_store: RunStore,
    execute_run: Callable[[RunInput], None],
    discard_sandbox: Callable[[str], None],
):
    """Does runs in a thread. execute_run waits for a run to end. One worker at a time."""
    with process_lock(lock_path):
        # Their sandboxes are deleted before they're marked as ended. Otherwise, if this
        # worker stops in between, the next one wouldn't know about them.
        for id in run_store.list_unfinished_runs():
            logger.warning("Run %s was interrupted", id)
            try:
                discard_sandbox(id)
            except Exception:
                logger.exception("Failed to delete the sandbox of run %s", id)
        # Not retried, since a task may already have pushed a branch or opened a PR
        run_store.end_interrupted_runs("The worker stopped before this run finished")

        stopping = False

        # Ctrl-C lets the current run finish. SIGTERM, which the app sends, kills it at
        # once with its commands (see _kill_group). A plain flag, since setting a
        # threading.Event in a signal handler can deadlock.
        def stop(*_):
            nonlocal stopping
            stopping = True

        signal.signal(signal.SIGINT, stop)

        runs = Thread(target=run_tasks, args=(run_store, execute_run, lambda: stopping))
        runs.start()
        logger.info("Worker ready")
        try:
            # The main thread only waits, since only it gets signals
            while not stopping and runs.is_alive():
                time.sleep(STOP_CHECK_SECONDS)
        finally:
            stopping = True
            runs.join()


def run():
    signal.signal(signal.SIGTERM, _kill_group)
    config = Config()
    logging.basicConfig(level=logging.DEBUG if config.debug else logging.INFO)
    if needs_upgrade(config.database_path):
        sys.exit("The database is from an older version. Run `main db migrate` first.")
    agent = create_agent(config)
    run_store = RunStore(config.database_path)
    run_worker(
        config.database_path.with_suffix(".worker.lock"),
        run_store,
        lambda run: do_run(run, agent, run_store),
        discard_sandbox,
    )
