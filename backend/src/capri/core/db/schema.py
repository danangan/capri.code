"""Creates the tables of a new database, and upgrades an older one. The revision is in
PRAGMA user_version, and the migrations match backend-go's, so either backend opens the
other's database."""

import os
import sqlite3
import tempfile
from contextlib import closing
from dataclasses import dataclass
from enum import Enum, auto
from pathlib import Path

import sqlcipher3

from ..security.encryption import database_key
from .engine import connect, is_plaintext


class OutdatedDatabaseError(Exception):
    pass


class State(Enum):
    NEW = auto()
    CURRENT = auto()
    OUTDATED = auto()
    UNKNOWN = auto()
    """From a newer app, or broken."""


@dataclass(frozen=True)
class Migration:
    revision: str
    statements: list[str]


MIGRATIONS = [
    Migration(
        "0001_baseline",
        [
            """CREATE TABLE IF NOT EXISTS system_data (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            created_at TEXT NOT NULL
        )""",
            """CREATE TABLE IF NOT EXISTS user_config (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            config TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
            """CREATE TABLE IF NOT EXISTS skills (
            name TEXT PRIMARY KEY,
            description TEXT NOT NULL,
            content TEXT NOT NULL,
            source TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
            updated_at TEXT NOT NULL
        )""",
            """CREATE TABLE IF NOT EXISTS tasks (
            id TEXT PRIMARY KEY,
            title TEXT,
            instruction TEXT NOT NULL,
            system_prompt TEXT,
            repo TEXT,
            repos TEXT NOT NULL DEFAULT '[]',
            base_branch TEXT,
            model TEXT,
            timeout_minutes INTEGER NOT NULL DEFAULT 15 CHECK (timeout_minutes > 0),
            queued INTEGER NOT NULL CHECK (queued IN (0, 1)),
            schedule TEXT,
            timezone TEXT,
            next_run_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
            """CREATE TABLE IF NOT EXISTS runs (
            id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL,
            status TEXT NOT NULL,
            result TEXT,
            started_at TEXT NOT NULL,
            finished_at TEXT
        )""",
            """CREATE INDEX IF NOT EXISTS runs_task_id ON runs (task_id, started_at DESC)""",
            """CREATE UNIQUE INDEX IF NOT EXISTS runs_unfinished
            ON runs (task_id) WHERE status IN ('running', 'cancelling')""",
            """CREATE TABLE IF NOT EXISTS logs (
            run_id TEXT NOT NULL,
            log TEXT NOT NULL
        )""",
            """CREATE INDEX IF NOT EXISTS logs_run_id ON logs (run_id)""",
            """CREATE TABLE IF NOT EXISTS chats (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            repo TEXT,
            repos TEXT NOT NULL DEFAULT '[]',
            base_branch TEXT,
            model TEXT NOT NULL,
            history TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
            """CREATE TABLE IF NOT EXISTS chat_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
            content TEXT NOT NULL,
            status TEXT NOT NULL,
            steps TEXT NOT NULL DEFAULT '[]',
            in_history INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )""",
            """CREATE INDEX IF NOT EXISTS chat_messages_chat_id ON chat_messages (chat_id)""",
            """CREATE UNIQUE INDEX IF NOT EXISTS chat_messages_unfinished
            ON chat_messages (chat_id) WHERE status IN ('pending', 'running', 'cancelling')""",
        ],
    ),
    Migration(
        "0002_log_ids",
        [
            """CREATE TABLE new_logs (id INTEGER PRIMARY KEY, run_id TEXT NOT NULL,
            log TEXT NOT NULL)""",
            """INSERT INTO new_logs (id, run_id, log) SELECT rowid, run_id, log FROM logs""",
            """DROP TABLE logs""",
            """ALTER TABLE new_logs RENAME TO logs""",
            """CREATE INDEX logs_run_id ON logs (run_id)""",
        ],
    ),
    Migration(
        "0003_task_disabled",
        [
            """ALTER TABLE tasks ADD COLUMN disabled INTEGER NOT NULL DEFAULT 0
            CHECK (disabled IN (0, 1))""",
        ],
    ),
    Migration(
        "0004_api_integrations",
        [
            """DROP TABLE IF EXISTS integration_instances""",
            """DROP TABLE IF EXISTS variables""",
            """CREATE TABLE api_integrations (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            description TEXT NOT NULL,
            auth_method TEXT NOT NULL CHECK (auth_method IN ('bearer_token')),
            base_url TEXT NOT NULL,
            secret TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        ],
    ),
    Migration(
        "0005_run_interruptions",
        [
            """ALTER TABLE runs ADD COLUMN history TEXT""",
            """ALTER TABLE runs ADD COLUMN interruptions INTEGER NOT NULL DEFAULT 0""",
            """DROP INDEX IF EXISTS runs_unfinished""",
            """CREATE UNIQUE INDEX runs_unfinished ON runs (task_id)
            WHERE status IN ('running', 'cancelling', 'interrupted')""",
        ],
    ),
    Migration(
        "0006_token_usage",
        [
            """ALTER TABLE chats ADD COLUMN input_tokens INTEGER NOT NULL DEFAULT 0""",
            """ALTER TABLE chats ADD COLUMN output_tokens INTEGER NOT NULL DEFAULT 0""",
            """ALTER TABLE chats ADD COLUMN context_tokens INTEGER NOT NULL DEFAULT 0""",
            """ALTER TABLE runs ADD COLUMN input_tokens INTEGER NOT NULL DEFAULT 0""",
            """ALTER TABLE runs ADD COLUMN output_tokens INTEGER NOT NULL DEFAULT 0""",
            """ALTER TABLE runs ADD COLUMN context_tokens INTEGER NOT NULL DEFAULT 0""",
        ],
    ),
    Migration(
        "0007_agent_secrets",
        [
            """CREATE TABLE agent_secrets (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            description TEXT NOT NULL,
            value TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        ],
    ),
    # Skills now live in folders the user picks, so saved ones are dropped
    Migration(
        "0008_skill_folders",
        [
            """DROP TABLE IF EXISTS skills""",
            """CREATE TABLE skill_folders (
            path TEXT PRIMARY KEY,
            added_at TEXT NOT NULL
        )""",
            """CREATE TABLE skills (
            name TEXT PRIMARY KEY,
            description TEXT NOT NULL,
            location TEXT NOT NULL,
            folder TEXT NOT NULL
        )""",
            """CREATE INDEX skills_folder ON skills (folder)""",
        ],
    ),
    # The Skills page says which files a scan left out, and when each skill was last seen
    Migration(
        "0009_skill_last_seen",
        [
            """ALTER TABLE skill_folders ADD COLUMN problems TEXT NOT NULL DEFAULT '[]'""",
            """ALTER TABLE skills ADD COLUMN last_seen_at TEXT NOT NULL DEFAULT ''""",
        ],
    ),
    # A run keeps the model it started with, even when its task's model changes later
    Migration(
        "0010_run_model",
        [
            """ALTER TABLE runs ADD COLUMN model TEXT""",
        ],
    ),
    # A system-wide key-value cache: long-lived results such as usage totals.
    Migration(
        "0011_cache",
        [
            """CREATE TABLE IF NOT EXISTS cache (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            expires_at TEXT NOT NULL
        )""",
            """CREATE INDEX IF NOT EXISTS cache_expires_at ON cache (expires_at)""",
        ],
    ),
    # Pinned chats and tasks share a section, in the order the user pinned them
    Migration(
        "0012_pinned_items",
        [
            """ALTER TABLE chats ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0 CHECK (pinned IN (0, 1))""",
            """ALTER TABLE chats ADD COLUMN pinned_at TEXT""",
            """ALTER TABLE tasks ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0 CHECK (pinned IN (0, 1))""",
            """ALTER TABLE tasks ADD COLUMN pinned_at TEXT""",
            """CREATE INDEX chats_pinned ON chats (pinned, pinned_at)""",
            """CREATE INDEX tasks_pinned ON tasks (pinned, pinned_at)""",
        ],
    ),
    # A scheduled task always has a time zone, so an empty one from before means UTC
    Migration(
        "0013_scheduled_task_timezone",
        [
            """UPDATE tasks SET timezone = 'UTC'
            WHERE schedule IS NOT NULL AND (timezone IS NULL OR timezone = '')""",
        ],
    ),
    Migration(
        "0014_runs_task_started_at_rowid",
        [
            """DROP INDEX IF EXISTS runs_task_id""",
            """CREATE INDEX IF NOT EXISTS runs_task_id ON runs (task_id, started_at DESC)""",
        ],
    ),
]

HEAD = MIGRATIONS[-1].revision
"""The newest revision."""

Connection = sqlcipher3.Connection | sqlite3.Connection


def get_state(conn: Connection) -> State:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version == 0:
        tables = conn.execute(
            "SELECT count(*) FROM sqlite_master"
            " WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchone()[0]
        return State.UNKNOWN if tables else State.NEW
    if version == len(MIGRATIONS):
        return State.CURRENT
    if 0 < version < len(MIGRATIONS):
        return State.OUTDATED
    return State.UNKNOWN


def migrate(conn: Connection, start: int = 0, stop: int = len(MIGRATIONS)):
    """Runs the migrations from index `start` up to `stop`, in `conn`'s transaction."""
    for migration in MIGRATIONS[start:stop]:
        for statement in migration.statements:
            try:
                conn.execute(statement)
            except sqlcipher3.Error as error:
                raise RuntimeError(f"{migration.revision}: {error}") from error
    conn.execute(f"PRAGMA user_version = {stop}")


def open_schema(path: Path):
    """Creates the tables of a new DB. Raises OutdatedDatabaseError if it has another
    version: the API and worker upgrade it before they start."""
    if is_plaintext(path):
        raise OutdatedDatabaseError(
            f"{path} isn't encrypted. Restart the app, and make sure it's up to date"
        )
    with closing(connect(path)) as conn:
        # Locks the DB first, so two processes can't both create the tables
        conn.execute("BEGIN IMMEDIATE")
        try:
            state = get_state(conn)
            if state is State.NEW:
                migrate(conn)
            elif state is not State.CURRENT:
                raise OutdatedDatabaseError(
                    f"{path} isn't at version {HEAD}."
                    " Restart the app, and make sure it's up to date"
                )
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise


def needs_upgrade(path: Path) -> bool:
    if not path.exists():
        return False
    if is_plaintext(path):
        return True
    with closing(connect(path, read_only=True)) as conn:
        return get_state(conn) is State.OUTDATED


def upgrade(path: Path):
    """Backs up the database, then upgrades it or changes nothing. No worker may be
    running, since it and its run need the old tables."""
    if is_plaintext(path):
        raise OutdatedDatabaseError(
            f"{path} isn't encrypted, and this backend won't convert it"
        )
    with closing(connect(path)) as conn:
        # Locks the DB first, so the backup has everything
        conn.execute("BEGIN IMMEDIATE")
        try:
            # Another process may have just upgraded it
            if get_state(conn) is State.OUTDATED:
                version = conn.execute("PRAGMA user_version").fetchone()[0]
                _back_up(path)
                migrate(conn, version)
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise


def backup_path(path: Path) -> Path:
    return path.with_name(f"{path.name}.before-{HEAD}")


def _back_up(path: Path):
    """With the same key as the DB. The caller holds the write lock, which still lets
    this connection read."""
    fd, temp_name = tempfile.mkstemp(dir=path.parent)
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        with (
            closing(connect(path)) as source,
            closing(connect(temp_path, key=database_key(path))) as backup,
        ):
            source.backup(backup)
        os.replace(temp_path, backup_path(path))
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise
