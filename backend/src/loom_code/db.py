"""Database commands. The desktop app runs `db migrate` after it stops a worker of
another version, and before it starts the API and worker, so nothing else uses the
database meanwhile."""

import logging
import signal
import sys

from .core.config import Config
from .core.database.upgrade import needs_upgrade, upgrade


def migrate():
    """Upgrades the database if it's from an older version of the app. On SIGTERM, rolls
    back the step in progress."""
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("Stopped by SIGTERM"))
    config = Config()
    logging.basicConfig(level=logging.DEBUG if config.debug else logging.INFO)
    if needs_upgrade(config.database_path):
        upgrade(config.database_path)
