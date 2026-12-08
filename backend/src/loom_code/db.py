import logging
import signal
import sys

from .core.config import Config
from .core.db.schema import needs_upgrade, upgrade


def migrate():
    """Upgrades the database if it's from an older version of the app. On SIGTERM, rolls
    back the step in progress."""
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("Stopped by SIGTERM"))
    config = Config()
    logging.basicConfig(level=logging.DEBUG if config.debug else logging.INFO)
    if needs_upgrade(config.database_path):
        upgrade(config.database_path)
