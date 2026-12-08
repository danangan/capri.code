"""Creates the tables of a new database, and upgrades an older one, with the Alembic
migrations."""

import os
import sqlite3
import tempfile
import threading
from contextlib import closing
from enum import Enum, auto
from functools import cache
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from alembic.script.revision import RevisionError
from alembic.util import CommandError
from sqlalchemy import Connection, Engine, inspect

from .engine import BUSY_TIMEOUT_SECONDS, create_sqlite_engine

MIGRATIONS = Path(__file__).with_name("migrations")

# Alembic keeps the running migration's context in module globals
_migrating = threading.Lock()


class OutdatedDatabaseError(Exception):
    pass


class State(Enum):
    NEW = auto()
    CURRENT = auto()
    OUTDATED = auto()
    UNKNOWN = auto()
    """From a newer app, from before Alembic, or broken."""


@cache
def _scripts() -> ScriptDirectory:
    return ScriptDirectory(str(MIGRATIONS))


def head() -> str:
    revision = _scripts().get_current_head()
    assert revision
    return revision


def get_state(conn: Connection) -> State:
    revision = MigrationContext.configure(conn).get_current_revision()
    if revision is None:
        return State.UNKNOWN if inspect(conn).get_table_names() else State.NEW
    if revision == head():
        return State.CURRENT
    try:
        known = _scripts().get_revision(revision) is not None
    except CommandError, RevisionError:
        known = False
    return State.OUTDATED if known else State.UNKNOWN


def migrate(conn: Connection, revision: str = "head"):
    """Upgrades to `revision`, in `conn`'s transaction."""
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.attributes["connection"] = conn
    # Always taken after the DB's lock, so threads can't wait for each other's
    with _migrating:
        command.upgrade(config, revision)


def open_schema(engine: Engine, path: Path):
    """Creates the tables of a new DB. Raises OutdatedDatabaseError if it has another
    version: the API and worker upgrade it before they start."""
    with engine.connect() as conn:
        # Locks the DB first, so two processes can't both create the tables
        conn.execution_options(immediate=True)
        with conn.begin():
            state = get_state(conn)
            if state is State.NEW:
                migrate(conn)
            elif state is not State.CURRENT:
                raise OutdatedDatabaseError(
                    f"{path} isn't at version {head()}."
                    " Restart the app, and make sure it's up to date."
                )


def needs_upgrade(path: Path) -> bool:
    if not path.exists():
        return False
    with create_sqlite_engine(path).connect() as conn, conn.begin():
        return get_state(conn) is State.OUTDATED


def upgrade(path: Path):
    """Backs up the database, then upgrades it or changes nothing. No worker may be
    running, since it and its run need the old tables."""
    with create_sqlite_engine(path).connect() as conn:
        # Locks the DB first, so the backup has everything
        conn.execution_options(immediate=True)
        with conn.begin():
            # Another process may have just upgraded it
            if get_state(conn) is not State.OUTDATED:
                return
            _back_up(path)
            migrate(conn)


def backup_path(path: Path) -> Path:
    return path.with_name(f"{path.name}.before-{head()}")


def _back_up(path: Path):
    # mkstemp makes it private, since the settings include encrypted secrets
    fd, temp_path = tempfile.mkstemp(dir=path.parent)
    os.close(fd)
    try:
        with (
            closing(sqlite3.connect(path, timeout=BUSY_TIMEOUT_SECONDS)) as source,
            closing(sqlite3.connect(temp_path)) as backup,
        ):
            source.backup(backup)
        os.replace(temp_path, backup_path(path))
    except BaseException:
        os.unlink(temp_path)
        raise
