import multiprocessing
import stat
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest

from capri.core.agent_secret.db_models import AgentSecretRow
from capri.core.api_integration.db_models import ApiIntegrationRow
from capri.core.chats.db_models import Chat, ChatMessage
from capri.core.db.cache_store import CacheRow, CacheStore
from capri.core.db.engine import DatabaseKeyError, connect, is_plaintext
from capri.core.db.orm import to_text
from capri.core.db import schema
from capri.core.db.schema import (
    MIGRATIONS,
    Migration,
    OutdatedDatabaseError,
    State,
    backup_path,
    get_state,
    migrate,
    needs_upgrade,
    upgrade,
)
from capri.core.db.store import BaseStore
from capri.core.db.system_data import SystemData
from capri.core.security.encryption import database_key
from capri.core.settings.db_models import UserConfigRow
from capri.core.skills.db_models import SkillFolderRow, SkillRow
from capri.core.tasks.db_models import Log, Run, Task

MODELS = [
    SystemData, CacheRow, UserConfigRow, SkillRow, SkillFolderRow, Task, Run, Log,
    Chat, ChatMessage, ApiIntegrationRow, AgentSecretRow,
]  # fmt: skip


@pytest.fixture
def path(tmp_path):
    return tmp_path / "data" / "test.db"


def execute(path, sql, *args, key=None):
    with closing(connect(path, key=key)) as conn:
        return conn.execute(sql, args).fetchall()


def dump(path, key=None):
    """The schema and every row."""
    tables = execute(path, "SELECT name, sql FROM sqlite_master ORDER BY name", key=key)
    rows = [
        execute(path, f'SELECT * FROM "{name}" ORDER BY rowid', key=key)
        for name, sql in tables
        if sql and sql.startswith("CREATE TABLE")
    ]
    version = execute(path, "PRAGMA user_version", key=key)
    return tables, rows, version


def at_revision(path, revision: int):
    """Creates the DB as the first `revision` migrations left it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(path)) as conn:
        migrate(conn, 0, revision)


def index_of(revision: str) -> int:
    return next(i for i, m in enumerate(MIGRATIONS) if m.revision == revision)


@pytest.fixture
def outdated(path):
    """At the revision before the newest, with a task."""
    at_revision(path, len(MIGRATIONS) - 1)
    execute(
        path,
        "INSERT INTO tasks (id, instruction, timeout_minutes, queued, created_at,"
        " updated_at) VALUES ('task', 'Do it', 15, 0, 'now', 'now')",
    )
    return path


def test_database_is_encrypted_and_reopens(path):
    BaseStore(path)
    execute(path, "INSERT INTO system_data VALUES ('k', 'v', 'now')")
    assert not is_plaintext(path)
    BaseStore(path)
    assert execute(path, "SELECT value FROM system_data WHERE key = 'k'") == [("v",)]


def test_database_requires_its_key(path):
    BaseStore(path)
    path.with_suffix(".key").unlink()
    with pytest.raises(DatabaseKeyError):
        connect(path)


def test_new_database_is_current(path):
    assert not needs_upgrade(path)
    BaseStore(path)
    with closing(connect(path)) as conn:
        assert get_state(conn) is State.CURRENT
    assert execute(path, "PRAGMA user_version") == [(len(MIGRATIONS),)]
    assert not needs_upgrade(path)


def test_upgrade_from_version_four(path):
    at_revision(path, 4)
    assert needs_upgrade(path)
    upgrade(path)
    assert backup_path(path).exists()
    columns = {row[1] for row in execute(path, "PRAGMA table_info(runs)")}
    assert {"history", "interruptions", "model"} <= columns
    with closing(connect(path)) as conn:
        assert get_state(conn) is State.CURRENT


def test_upgrade_from_the_previous_revision_keeps_rows(outdated):
    assert needs_upgrade(outdated)
    upgrade(outdated)
    assert execute(outdated, "SELECT pinned, pinned_at FROM tasks") == [(0, None)]
    execute(
        outdated,
        "INSERT INTO agent_secrets VALUES ('s', 'KEY', 'One', 'x', 'now', 'now')",
    )
    assert execute(
        outdated, "SELECT count(*) FROM sqlite_master WHERE name = 'cache'"
    ) == [(1,)]


def test_upgrade_gives_scheduled_tasks_a_timezone(path):
    at_revision(path, index_of("0013_scheduled_task_timezone"))
    for task_id, schedule, timezone in [
        ("empty", "0 9 * * *", ""),
        ("null", "0 9 * * *", None),
        ("jakarta", "0 9 * * *", "Asia/Jakarta"),
        ("one-time", None, None),
    ]:
        execute(
            path,
            "INSERT INTO tasks (id, instruction, timeout_minutes, queued, schedule,"
            " timezone, created_at, updated_at) VALUES (?, ?, 15, 0, ?, ?, 'now', 'now')",
            task_id,
            task_id,
            schedule,
            timezone,
        )
    upgrade(path)
    assert dict(execute(path, "SELECT id, timezone FROM tasks")) == {
        "empty": "UTC",
        "null": "UTC",
        "jakarta": "Asia/Jakarta",
        "one-time": None,
    }


def test_backup_is_private_and_complete(outdated):
    before = dump(outdated)
    upgrade(outdated)
    backup = backup_path(outdated)
    assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    assert dump(backup, key=database_key(outdated)) == before


def test_failed_upgrade_changes_nothing(outdated, monkeypatch):
    before = dump(outdated)
    broken = [*MIGRATIONS[:-1], Migration("broken", ["NOPE"])]
    monkeypatch.setattr(schema, "MIGRATIONS", broken)
    with pytest.raises(RuntimeError, match="broken"):
        upgrade(outdated)
    assert dump(outdated) == before


def test_upgrade_only_happens_once(outdated):
    upgrade(outdated)
    after = dump(outdated)
    modified = backup_path(outdated).stat().st_mtime_ns
    upgrade(outdated)
    assert (dump(outdated), backup_path(outdated).stat().st_mtime_ns) == (
        after,
        modified,
    )


def test_processes_can_upgrade_at_once(outdated):
    before = dump(outdated)
    with multiprocessing.get_context("spawn").Pool(4) as pool:
        pool.map(upgrade, [outdated] * 4)
    assert not needs_upgrade(outdated)
    assert dump(backup_path(outdated), key=database_key(outdated)) == before


@pytest.mark.parametrize("version", [0, len(MIGRATIONS) + 1])
def test_unknown_versions_are_refused_and_left_alone(path, version):
    path.parent.mkdir(parents=True)
    execute(path, "CREATE TABLE tasks (id TEXT PRIMARY KEY)")
    execute(path, f"PRAGMA user_version = {version}")
    before = dump(path)
    assert not needs_upgrade(path)
    upgrade(path)
    with pytest.raises(OutdatedDatabaseError):
        BaseStore(path)
    assert dump(path) == before


def test_stores_refuse_an_outdated_database(outdated):
    before = dump(outdated)
    with pytest.raises(OutdatedDatabaseError):
        BaseStore(outdated)
    assert dump(outdated) == before


def test_threads_can_create_databases_at_once(tmp_path):
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda i: BaseStore(tmp_path / f"{i}.db"), range(32)))
    assert not any(needs_upgrade(tmp_path / f"{i}.db") for i in range(32))


def test_models_match_the_schema(path):
    """The schema comes from the migrations, so this checks the models agree: every
    table has a model with the same columns, and only nullable columns are optional.
    SQLite reports primary keys as nullable."""
    BaseStore(path)
    tables = {
        name
        for (name,) in execute(
            path,
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name NOT LIKE 'sqlite_%'",
        )
    }
    assert {model.__tablename__ for model in MODELS} == tables
    for model in MODELS:
        schema = {
            name: bool(not_null)
            for _, name, _, not_null, _, _ in execute(
                path, f"PRAGMA table_info({model.__tablename__})"
            )
        }
        columns = {
            column.name: not column.nullable
            for column in model.__table__.columns
            if not column.primary_key
        }
        assert set(columns) | {c.name for c in model.__table__.primary_key} == set(
            schema
        ), model.__tablename__
        assert columns == {name: schema[name] for name in columns}, model.__tablename__


def test_cache_store_keeps_fresh_entries_and_drops_expired_ones(path):
    store = CacheStore(path)

    def later(seconds):
        return to_text(datetime.now(UTC) + timedelta(seconds=seconds))

    assert store.get("missing") is None
    store.set("a", "one", later(10))
    store.set("a", "two", later(10))
    assert store.get("a") == "two"

    store.set("b", "old", later(-10))
    assert store.get("b") is None

    store.set("c", "old", later(-5))
    store.clean_expired()
    assert execute(path, "SELECT key FROM cache") == [("a",)]

    store.delete("a")
    assert store.get("a") is None
    store.delete("a")
