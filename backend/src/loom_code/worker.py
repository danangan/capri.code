import logging
import os
import signal
import sys

from .core.agent import task
from .core.config import Config
from .core.database.upgrade import needs_upgrade
from .core.sandbox.provider import discard_sandbox
from .core.tasks.run_store import RunStore
from .core.worker.worker import do_run, run_worker


def _kill_group(*_):
    """Interrupts any run, and kills its commands, which could otherwise create a VM
    after the next worker has cleaned up. The next worker deletes its VM and marks it as
    failed. Its process group is its own, or launchd's job, with uv or PyInstaller's
    launcher."""
    os.killpg(os.getpgrp(), signal.SIGKILL)


def worker():
    signal.signal(signal.SIGTERM, _kill_group)
    config = Config()
    logging.basicConfig(level=logging.DEBUG if config.debug else logging.INFO)
    if needs_upgrade(config.database_path):
        sys.exit("The database is from an older version. Run `main db migrate` first.")
    agent = task.create(config)
    run_store = RunStore(config.database_path)
    run_worker(
        config.database_path.with_suffix(".worker.lock"),
        run_store,
        lambda run: do_run(run, agent, run_store),
        discard_sandbox,
    )
