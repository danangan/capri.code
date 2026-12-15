import multiprocessing
import os
import stat
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest
from alembic.autogenerate import produce_migrations
from alembic.runtime.migration import MigrationContext
from shared import start_next_run

from capri.core.db import schema
from capri.core.db.autogenerate import (
    compare_type,
    ignore_nullable_primary_keys,
)
from capri.core.db.engine import connect, create_sqlite_engine, is_plaintext
from capri.core.db.metadata import metadata
from capri.core.db.schema import (
    OutdatedDatabaseError,
    backup_path,
    migrate,
    needs_upgrade,
    upgrade,
)
from capri.core.security.encryption import database_key
from capri.core.tasks.dto import TaskDTO, TaskStatus
from capri.core.tasks.run_store import RunStore
from capri.core.tasks.task_store import TaskStore

FIRST_REVISION = "0001_baseline"


@pytest.fixture
def path(tmp_path):
    return tmp_path / "tasks.db"


@pytest.fixture
def backup(path):
    return backup_path(path)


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
    return tables, rows


@pytest.fixture
def outdated(path):
    """At the first revision, with a task, its run and logs whose rowids have gaps."""
    with create_sqlite_engine(path).connect() as conn, conn.begin():
        migrate(conn, FIRST_REVISION)
    execute(
        path,
        "INSERT INTO tasks (id, instruction, queued, created_at, updated_at)"
        " VALUES ('a', 'Hi', 0, '1', '2')",
    )
    execute(
        path, "INSERT INTO runs VALUES ('run', 'a', 'success', 'result', '1', NULL)"
    )
    for rowid in (4, 9):
        execute(
            path,
            "INSERT INTO logs (rowid, run_id, log)"
            " VALUES (?, 'run', json_object('content', ?))",
            rowid,
            f"log {rowid}",
        )
    return path


def test_upgrade_keeps_everything(outdated, backup):
    before = dump(outdated)
    assert needs_upgrade(outdated)
    upgrade(outdated)
    assert not needs_upgrade(outdated)

    assert dump(backup, key=database_key(outdated)) == before
    assert execute(outdated, "SELECT version_num FROM alembic_version") == [
        (schema.head(),)
    ]
    logs = RunStore(outdated).get_logs("run")
    assert [(log["seq"], log["content"]) for log in logs] == [
        (4, "log 4"),
        (9, "log 9"),
    ]
    task = TaskStore(outdated).get_task("a")
    assert task and task["status"] == TaskStatus.SUCCESS
    assert execute(outdated, "PRAGMA integrity_check") == [("ok",)]


def decrypt(path):
    """Replaces the DB with a plaintext copy, as older versions of the app made."""
    plaintext = path.with_name("plaintext.db")
    with closing(connect(path)) as conn:
        conn.execute("ATTACH DATABASE ? AS plaintext KEY ''", (str(plaintext),))
        conn.execute("SELECT sqlcipher_export('plaintext')")
    plaintext.replace(path)


def test_plaintext_databases_are_encrypted_by_the_upgrade(outdated, backup):
    before = dump(outdated)
    decrypt(outdated)
    assert is_plaintext(outdated)
    old_backup = outdated.with_name(f"{outdated.name}.before-0000_older")
    old_backup.write_bytes(outdated.read_bytes())
    assert needs_upgrade(outdated)
    with pytest.raises(OutdatedDatabaseError, match="isn't encrypted"):
        TaskStore(outdated)

    upgrade(outdated)
    assert not is_plaintext(outdated)
    assert not needs_upgrade(outdated)
    assert dump(backup, key=database_key(outdated)) == before
    assert b"CREATE TABLE" not in outdated.read_bytes()
    assert TaskStore(outdated).get_task("a")
    assert {p.name for p in outdated.parent.iterdir()} == {
        outdated.name,
        outdated.with_suffix(".key").name,
        backup.name,
    }


def test_current_plaintext_databases_are_encrypted_by_the_upgrade(path):
    TaskStore(path).create_task(TaskDTO(instruction="Fix", repos=["o/r"]))
    before = dump(path)
    decrypt(path)
    assert needs_upgrade(path)
    upgrade(path)
    assert not is_plaintext(path)
    assert dump(path) == before
    assert not backup_path(path).exists()


def test_upgraded_and_new_databases_have_the_same_schema(outdated, tmp_path):
    upgrade(outdated)
    new = tmp_path / "new.db"
    TaskStore(new)

    def schema(path):
        return execute(
            path,
            "SELECT type, name, sql FROM sqlite_master WHERE sql IS NOT NULL"
            " ORDER BY name",
        )

    assert schema(outdated) == schema(new)


def test_backup_is_private_and_complete(outdated, backup):
    outdated.chmod(0o644)
    execute(outdated, "INSERT INTO user_config VALUES (1, '{}', 'secret')")
    before = dump(outdated)
    upgrade(outdated)
    assert dump(backup, key=database_key(outdated)) == before
    assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    assert {p.name for p in outdated.parent.iterdir()} == {
        outdated.name,
        outdated.with_suffix(".key").name,
        backup.name,
    }
    assert not is_plaintext(backup)
    assert execute(outdated, "SELECT updated_at FROM user_config") == [("secret",)]


def test_failed_upgrade_changes_nothing(outdated, monkeypatch):
    def fail(conn):
        migrate(conn)
        raise RuntimeError("Broken migration")

    monkeypatch.setattr(schema, "migrate", fail)
    before = dump(outdated)
    with pytest.raises(RuntimeError, match="Broken migration"):
        upgrade(outdated)
    assert dump(outdated) == before
    assert needs_upgrade(outdated)

    monkeypatch.undo()
    upgrade(outdated)
    assert not needs_upgrade(outdated)


def test_upgrade_only_happens_once(outdated, backup):
    upgrade(outdated)
    modified = backup.stat().st_mtime_ns
    after = dump(outdated)
    upgrade(outdated)
    assert (dump(outdated), backup.stat().st_mtime_ns) == (after, modified)


def test_processes_can_upgrade_at_once(outdated, backup):
    before = dump(outdated)
    with multiprocessing.get_context("spawn").Pool(4) as pool:
        pool.map(upgrade, [outdated] * 4)
    assert not needs_upgrade(outdated)
    assert dump(backup, key=database_key(outdated)) == before


def test_new_databases_do_not_need_an_upgrade(path):
    assert not needs_upgrade(path)
    TaskStore(path).create_task(TaskDTO(instruction="Fix", repos=["o/r"]))
    assert not needs_upgrade(path)
    assert start_next_run(RunStore(path))


@pytest.mark.parametrize("version", [0, 8])
def test_databases_from_before_alembic_are_refused(path, version):
    execute(path, "CREATE TABLE tasks (id TEXT PRIMARY KEY)")
    execute(path, f"PRAGMA user_version = {version}")
    before = dump(path)
    assert not needs_upgrade(path)
    upgrade(path)
    with pytest.raises(OutdatedDatabaseError):
        TaskStore(path)
    assert dump(path) == before


@pytest.mark.parametrize("store", [TaskStore, RunStore])
def test_stores_do_not_change_other_versions(outdated, store):
    before = dump(outdated)
    with pytest.raises(OutdatedDatabaseError):
        store(outdated)
    assert dump(outdated) == before

    upgrade(outdated)
    execute(outdated, "UPDATE alembic_version SET version_num = 'from_a_newer_app'")
    newer = dump(outdated)
    with pytest.raises(OutdatedDatabaseError):
        store(outdated)
    assert not needs_upgrade(outdated)
    upgrade(outdated)
    assert dump(outdated) == newer


def test_tables_match_the_migrations(path):
    TaskStore(path)
    with create_sqlite_engine(path).connect() as conn:
        context = MigrationContext.configure(
            conn, opts={"compare_type": compare_type, "target_metadata": metadata}
        )
        script = produce_migrations(context, metadata)
    ignore_nullable_primary_keys(context, None, [script])
    assert script.upgrade_ops
    assert script.upgrade_ops.is_empty()


def test_threads_can_create_databases_at_once(tmp_path):
    with ThreadPoolExecutor(8) as pool:
        stores = list(pool.map(lambda i: TaskStore(tmp_path / f"{i}.db"), range(32)))
    assert all(store.list_tasks(1)["total"] == 0 for store in stores)


def test_migrate_command_upgrades_and_the_api_refuses_until_then(outdated, backup):
    env = {
        **os.environ,
        "DATABASE_PATH": str(outdated),
        "CAPRI_ENV_FILE": os.devnull,
        "CAPRI_API_TOKEN": "x" * 32,
        # Config's required settings, which .env only gives when run from backend/
        "GH_AUTHOR_NAME": "test",
        "GH_AUTHOR_EMAIL": "test@example.invalid",
        "DEBUG": "false",
    }
    api = subprocess.run(
        [sys.executable, "-c", "from capri.core.api import run; run()"],
        check=False,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert api.returncode != 0
    assert "Run `main db migrate` first" in api.stderr

    migrate_command = [sys.executable, "-m", "capri.main", "db", "migrate"]
    subprocess.run(
        migrate_command, env=env, stdin=subprocess.DEVNULL, check=True, timeout=60
    )
    assert not needs_upgrade(outdated)
    assert backup.exists()
