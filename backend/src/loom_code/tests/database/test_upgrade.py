import multiprocessing
import os
import sqlite3
import stat
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest
from alembic.autogenerate import produce_migrations
from alembic.runtime.migration import MigrationContext

from loom_code.core.database import legacy_upgrade
from loom_code.core.database.autogenerate import (
    compare_type,
    ignore_nullable_primary_keys,
)
from loom_code.core.database.engine import create_sqlite_engine
from loom_code.core.database.metadata import metadata
from loom_code.core.database.schema import ALEMBIC_USER_VERSION, OutdatedDatabaseError
from loom_code.core.database.upgrade import backup_path, needs_upgrade, upgrade
from loom_code.core.integrations.store import InstanceStore
from loom_code.core.tasks.models import TaskRequest, TaskStatus
from loom_code.core.tasks.run_store import RunStore
from loom_code.core.tasks.store import TaskStore

# Before runs, schedules and logs
FIRST_SCHEMA = """
CREATE TABLE tasks (
    id TEXT PRIMARY KEY, instruction TEXT NOT NULL, repo TEXT NOT NULL,
    base_branch TEXT NOT NULL, model TEXT, status TEXT NOT NULL, result TEXT,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
"""
LOGS_SCHEMA = """
CREATE TABLE logs (
    id TEXT NOT NULL, -- The task's ID
    log TEXT NOT NULL CHECK (json_valid(log))
);
CREATE INDEX logs_id ON logs (id);
"""
# The last one before versions. Dropping columns edits this text, so the comments matter.
RUNS_SCHEMA = (
    """
CREATE TABLE tasks (
    id TEXT PRIMARY KEY,
    instruction TEXT NOT NULL,
    repo TEXT NOT NULL,
    base_branch TEXT NOT NULL,
    model TEXT,
    status TEXT NOT NULL, -- The latest run's, unless it's waiting for one
    result TEXT, -- Only written by versions without runs
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    schedule TEXT, -- Cron, or NULL for a one-time task
    timezone TEXT,
    next_run_at TEXT
);
CREATE TABLE runs (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    status TEXT NOT NULL,
    result TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT
);
CREATE INDEX runs_task_id ON runs (task_id, started_at);
CREATE UNIQUE INDEX runs_unfinished
    ON runs (task_id) WHERE status IN ('running', 'cancelling');
"""
    + LOGS_SCHEMA
)

# Before titles
VERSION_1_SCHEMA = """
CREATE TABLE tasks (
    id TEXT PRIMARY KEY,
    instruction TEXT NOT NULL,
    repo TEXT NOT NULL,
    base_branch TEXT NOT NULL,
    model TEXT,
    queued INTEGER NOT NULL CHECK (queued IN (0, 1)),
    schedule TEXT, -- Cron, or NULL for a one-time task
    timezone TEXT,
    next_run_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE runs (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    status TEXT NOT NULL,
    result TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT
);
CREATE INDEX runs_task_id ON runs (task_id, started_at);
CREATE UNIQUE INDEX runs_unfinished
    ON runs (task_id) WHERE status IN ('running', 'cancelling');
CREATE TABLE logs (
    run_id TEXT NOT NULL,
    log TEXT NOT NULL CHECK (json_valid(log))
);
CREATE INDEX logs_run_id ON logs (run_id);
PRAGMA user_version = 1;
"""

# Before system prompts, when tasks needed a repo
VERSION_2_SCHEMA = VERSION_1_SCHEMA.replace(
    "    instruction TEXT", "    title TEXT,\n    instruction TEXT", 1
).replace("user_version = 1", "user_version = 2")

# Before instances of integrations
VERSION_3_SCHEMA = (
    VERSION_2_SCHEMA.replace(
        "    repo TEXT NOT NULL", "    system_prompt TEXT,\n    repo TEXT"
    )
    .replace("base_branch TEXT NOT NULL", "base_branch TEXT")
    .replace("user_version = 2", "user_version = 3")
    + """
CREATE TABLE integrations (
    integration_id TEXT PRIMARY KEY,
    status TEXT NOT NULL CHECK (status IN ('enabled', 'disabled')),
    updated_at TEXT NOT NULL
);
"""
)


@pytest.fixture
def path(tmp_path):
    return tmp_path / "tasks.db"


@pytest.fixture
def backup(path):
    return backup_path(path)


def execute(path, sql, *args):
    with closing(sqlite3.connect(path)) as conn, conn:
        return conn.execute(sql, args).fetchall()


def create(path, schema):
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript(schema)


def dump(path):
    with closing(sqlite3.connect(path)) as conn:
        return list(conn.iterdump())


def add_task(path, id, status, result=None, schedule=None):
    execute(
        path,
        "INSERT INTO tasks (id, instruction, repo, base_branch, status, result,"
        " created_at, updated_at) VALUES (?, 'Fix', 'o/r', 'main', ?, ?, '1', '2')",
        id,
        status,
        result,
    )
    if schedule:
        execute(
            path,
            "UPDATE tasks SET schedule = ?, timezone = 'UTC', next_run_at = '9999'"
            " WHERE id = ?",
            schedule,
            id,
        )


def add_run(path, id, task_id, status, started_at, result=None):
    execute(
        path,
        "INSERT INTO runs VALUES (?, ?, ?, ?, ?, NULL)",
        id,
        task_id,
        status,
        result,
        started_at,
    )


def add_log(path, id, content):
    execute(path, "INSERT INTO logs VALUES (?, json_object('content', ?))", id, content)


def contents(runs, run_id):
    return [log["content"] for log in runs.get_logs(run_id)]


# Task, its status, its runs' statuses, and its schedule
TASKS = [
    ("queued", "pending", [], None),
    ("retried", "pending", ["failed"], None),
    ("running", "running", ["failed", "running"], None),
    ("cancelling", "cancelling", ["cancelling"], None),
    ("success", "success", ["failed", "success"], None),
    ("failed", "failed", ["success", "failed"], None),
    ("cancelled", "cancelled", ["cancelled"], None),
    ("never-ran", "cancelled", [], None),
    ("waiting", "scheduled", [], "0 * * * *"),
    ("scheduled-success", "success", ["success"], "0 * * * *"),
    ("scheduled-retry", "pending", ["failed"], "0 * * * *"),
]


@pytest.fixture
def latest(path):
    """The last version before versions were numbered."""
    create(path, RUNS_SCHEMA)
    for id, status, run_statuses, schedule in TASKS:
        add_task(path, id, status, schedule=schedule)
        for i, run_status in enumerate(run_statuses):
            add_run(path, f"{id}-{i}", id, run_status, str(i), f"result {i}")
            add_log(path, f"{id}-{i}", f"log {i}")
    return path


def test_upgrade_keeps_everything(latest, backup):
    assert needs_upgrade(latest)
    runs_before = execute(latest, "SELECT * FROM runs ORDER BY rowid")
    logs_before = execute(latest, "SELECT rowid, * FROM logs ORDER BY rowid")
    upgrade(latest)
    assert not needs_upgrade(latest)

    tasks, runs = TaskStore(latest), RunStore(latest)
    for id, status, run_statuses, schedule in TASKS:
        task = tasks.get_task(id)
        assert task
        assert (id, task["status"], task["schedule"]) == (id, status, schedule)
        assert task["next_run_at"] == ("9999" if schedule else None)
        assert (task["created_at"], task["updated_at"]) == ("1", "2")
        page = runs.list_runs(id, 10)
        assert [r["status"] for r in page["items"]] == run_statuses[::-1]
        for i in range(len(run_statuses)):
            assert contents(runs, f"{id}-{i}") == [f"log {i}"]
    assert execute(latest, "SELECT * FROM runs ORDER BY rowid") == runs_before
    # Their rowid is now their id
    logs = execute(latest, "SELECT id, run_id, log FROM logs ORDER BY id")
    assert logs == logs_before
    assert execute(latest, "PRAGMA integrity_check") == [("ok",)]

    queued = []
    runs.end_interrupted_runs("interrupted")
    while run := runs.start_next_run():
        queued.append(run.task_id)
    assert sorted(queued) == ["queued", "retried", "scheduled-retry"]


@pytest.mark.parametrize(
    "schema",
    [RUNS_SCHEMA, VERSION_1_SCHEMA, VERSION_2_SCHEMA, VERSION_3_SCHEMA],
)
def test_upgraded_and_new_databases_have_the_same_tables(path, tmp_path, schema):
    create(path, schema)
    upgrade(path)
    new = tmp_path / "new.db"
    for db in (path, new):
        TaskStore(db)

    def tables(path):
        return {
            table: {
                (name, type, not_null)
                for _, name, type, not_null, *_ in execute(
                    path, f"PRAGMA table_info({table})"
                )
            }
            for table in ("tasks", "runs", "logs")
        }

    def indexes(path):
        return execute(
            path,
            "SELECT name FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL"
            " ORDER BY name",
        )

    assert tables(path) == tables(new)
    assert indexes(path) == indexes(new)
    for db in (path, new):
        assert execute(db, "PRAGMA user_version") == [(ALEMBIC_USER_VERSION,)]


def test_upgrade_from_version_1_keeps_everything(path, backup):
    create(path, VERSION_1_SCHEMA)
    for id, queued in (("queued", 1), ("done", 0)):
        execute(
            path,
            "INSERT INTO tasks (id, instruction, repo, base_branch, queued,"
            " created_at, updated_at) VALUES (?, 'Fix', 'o/r', 'main', ?, '1', '2')",
            id,
            queued,
        )
    add_run(path, "run", "done", "success", "1", "result")
    add_log(path, "run", "log")
    before = dump(path)
    tasks_before = execute(path, "SELECT * FROM tasks")
    upgrade(path)

    assert dump(backup) == before
    old_columns = (
        "id, instruction, repo, base_branch, model, queued, schedule, timezone,"
        " next_run_at, created_at, updated_at"
    )
    assert execute(path, f"SELECT {old_columns} FROM tasks") == tasks_before
    added = execute(path, "SELECT DISTINCT title, system_prompt FROM tasks")
    assert added == [(None, None)]
    tasks, runs = TaskStore(path), RunStore(path)
    statuses = [tasks.get_task(id)["status"] for id in ("queued", "done")]
    assert statuses == [TaskStatus.PENDING, TaskStatus.SUCCESS]
    assert runs.list_runs("done", 1)["items"][0]["result"] == "result"
    assert contents(runs, "run") == ["log"]


def test_upgrade_from_version_2_keeps_everything(path, backup):
    create(path, VERSION_2_SCHEMA)
    columns = (
        "rowid, id, title, instruction, repo, base_branch, model, queued, schedule,"
        " timezone, next_run_at, created_at, updated_at"
    )
    for rowid, id in ((9, "a"), (3, "b"), (7, "c")):
        execute(
            path,
            f"INSERT INTO tasks ({columns}) VALUES (?, ?, 'Title', 'Fix', 'o/r', 'dev',"
            " 'model', 0, '0 * * * *', 'UTC', '9999', '1', '2')",
            rowid,
            id,
        )
    before = dump(path)
    select = f"SELECT {columns} FROM tasks ORDER BY rowid"
    tasks_before = execute(path, select)
    upgrade(path)

    assert dump(backup) == before
    assert execute(path, select) == tasks_before
    tasks = TaskStore(path)
    # They were created at the same time, so this depends on rowid
    assert [task["id"] for task in tasks.list_tasks(10)["items"]] == ["a", "c", "b"]
    assert execute(path, "PRAGMA integrity_check") == [("ok",)]

    request = TaskRequest(instruction="Hi", system_prompt="Be brief")
    general = tasks.get_task(tasks.create_task(request))
    assert general
    assert general["repo"] is None
    assert "base_branch" not in general


def get_instances(path):
    return [
        (i.integration_id, i.name, i.status, i.secrets, i.static)
        for i in InstanceStore(path).list_instances()
    ]


def test_old_variable_instances_are_dropped(path):
    create(path, VERSION_2_SCHEMA)
    execute(
        path,
        "CREATE TABLE plugins (plugin_id TEXT PRIMARY KEY, status TEXT NOT NULL"
        " CHECK (status IN ('enabled', 'disabled')), updated_at TEXT NOT NULL)",
    )
    execute(path, "INSERT INTO plugins VALUES ('jira', 'enabled', '1')")
    upgrade(path)
    assert get_instances(path) == []


@pytest.mark.parametrize("status", ["enabled", "disabled"])
def test_upgrade_from_version_3_keeps_everything(path, backup, status):
    create(path, VERSION_3_SCHEMA)
    execute(
        path,
        "INSERT INTO tasks (rowid, id, title, instruction, system_prompt, queued,"
        " created_at, updated_at) VALUES (5, 'a', 'Title', 'Hi', 'Be brief', 1, '1', '2')",
    )
    add_run(path, "run", "a", "success", "1", "result")
    execute(
        path,
        "INSERT INTO integrations VALUES ('jira', ?, '3'), ('unknown', 'enabled', '3')",
        status,
    )
    before = dump(path)
    tasks_before = execute(path, "SELECT rowid, * FROM tasks")
    runs_before = execute(path, "SELECT * FROM runs")
    upgrade(path)

    assert dump(backup) == before
    # Added by the upgrade: repos, and the default 15-minute timeout
    with_repos = [(*row, "[]", 15) for row in tasks_before]
    assert execute(path, "SELECT rowid, * FROM tasks") == with_repos
    assert execute(path, "SELECT * FROM runs") == runs_before
    assert execute(path, "PRAGMA integrity_check") == [("ok",)]
    task = TaskStore(path).get_task("a")
    assert task and task["system_prompt"] == "Be brief"
    assert get_instances(path) == []
    tables = execute(path, "SELECT name FROM sqlite_master WHERE name = 'integrations'")
    assert tables == []


@pytest.mark.parametrize("has_table", [False, True])
def test_upgrade_from_version_3_without_integrations(path, has_table):
    create(path, VERSION_3_SCHEMA)
    if not has_table:
        execute(path, "DROP TABLE integrations")
    upgrade(path)
    assert get_instances(path) == []
    # Its tables are the same as a new database's
    new = path.with_name("new.db")
    InstanceStore(new)
    info = "PRAGMA table_info(integration_instances)"
    assert execute(path, info) == execute(new, info)


def test_failed_upgrade_from_version_2_changes_nothing(path, monkeypatch):
    create(path, VERSION_2_SCHEMA)
    before = dump(path)

    def fail(conn):
        conn.execute("DROP TABLE tasks")
        raise RuntimeError("Out of disk space")

    monkeypatch.setattr(legacy_upgrade, "_make_tasks_general", fail)
    with pytest.raises(RuntimeError):
        upgrade(path)
    assert dump(path) == before
    assert needs_upgrade(path)


def test_backup_is_private_and_complete(latest, backup):
    latest.chmod(0o644)
    execute(latest, "CREATE TABLE user_config (config TEXT)")
    execute(latest, "INSERT INTO user_config VALUES ('secret')")
    before = dump(latest)
    upgrade(latest)
    assert dump(backup) == before
    assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    assert {p.name for p in latest.parent.iterdir()} == {latest.name, backup.name}
    assert execute(latest, "SELECT * FROM user_config") == [("secret",)]


def test_failed_upgrade_changes_nothing(latest):
    execute(latest, "UPDATE tasks SET status = 'success' WHERE id = 'failed'")
    before = dump(latest)
    with pytest.raises(RuntimeError, match="1 task"):
        upgrade(latest)
    assert dump(latest) == before
    assert needs_upgrade(latest)

    execute(latest, "UPDATE tasks SET status = 'failed' WHERE id = 'failed'")
    upgrade(latest)
    assert not needs_upgrade(latest)


def test_upgrade_only_happens_once(latest, backup):
    upgrade(latest)
    modified = backup.stat().st_mtime_ns
    after = dump(latest)
    upgrade(latest)
    assert (dump(latest), backup.stat().st_mtime_ns) == (after, modified)


def test_processes_can_upgrade_at_once(latest, backup):
    before = dump(latest)
    with multiprocessing.get_context("spawn").Pool(4) as pool:
        pool.map(upgrade, [latest] * 4)
    assert not needs_upgrade(latest)
    assert dump(backup) == before


@pytest.mark.parametrize("schema", [FIRST_SCHEMA, FIRST_SCHEMA + LOGS_SCHEMA])
def test_tasks_from_before_runs_get_one(path, schema):
    create(path, schema)
    expected = {
        "success": ("success", "done"),
        "failed": ("failed", "broken"),
        "no-result": ("failed", None),
        "running": ("running", None),
    }
    for id, (status, result) in expected.items():
        add_task(path, id, status, result)
    add_task(path, "pending", "pending")
    if "logs" in schema:
        add_task(path, "retried", "pending")
        for id in ("success", "retried"):
            add_log(path, id, f"{id} log")
    upgrade(path)

    tasks, runs = TaskStore(path), RunStore(path)
    for id, (status, result) in expected.items():
        task, page = tasks.get_task(id), runs.list_runs(id, 10)
        assert task
        assert (task["status"], page["total"]) == (status, 1)
        run = page["items"][0]
        assert (run["status"], run["result"]) == (status, result)
    assert runs.list_runs("pending", 10)["total"] == 0
    if "logs" in schema:
        assert contents(runs, "success") == ["success log"]
        assert runs.list_runs("retried", 10)["items"][0]["status"] == "failed"
        retried = tasks.get_task("retried")
        assert retried and retried["status"] == TaskStatus.PENDING


def test_result_saved_by_a_worker_from_before_runs_is_kept(path):
    create(path, RUNS_SCHEMA)
    add_task(path, "task", "success", "PR")
    add_run(path, "task", "task", "running", "1")
    upgrade(path)
    run = RunStore(path).list_runs("task", 10)["items"][0]
    assert (run["status"], run["result"]) == ("success", "PR")


def test_new_databases_do_not_need_an_upgrade(path):
    assert not needs_upgrade(path)
    TaskStore(path).create_task(TaskRequest(instruction="Fix", repo="o/r"))
    assert not needs_upgrade(path)
    assert RunStore(path).start_next_run()


@pytest.mark.parametrize("store", [TaskStore, RunStore])
def test_stores_do_not_change_other_versions(latest, store):
    before = dump(latest)
    with pytest.raises(OutdatedDatabaseError):
        store(latest)
    assert dump(latest) == before

    upgrade(latest)
    newer = dump(latest)
    execute(latest, f"PRAGMA user_version = {ALEMBIC_USER_VERSION + 1}")
    with pytest.raises(OutdatedDatabaseError):
        store(latest)
    assert not needs_upgrade(latest)

    execute(latest, f"PRAGMA user_version = {ALEMBIC_USER_VERSION}")
    execute(latest, "UPDATE alembic_version SET version_num = 'from_a_newer_app'")
    newer = dump(latest)
    with pytest.raises(OutdatedDatabaseError):
        store(latest)
    assert not needs_upgrade(latest)
    upgrade(latest)
    assert dump(latest) == newer


def test_upgrade_from_the_last_version_before_alembic(path, backup):
    create(path, VERSION_3_SCHEMA)
    with closing(sqlite3.connect(path, isolation_level=None)) as conn:
        legacy_upgrade.upgrade(conn)
    execute(
        path,
        "INSERT INTO tasks (id, instruction, queued, created_at, updated_at)"
        " VALUES ('a', 'Hi', 0, '1', '2')",
    )
    add_run(path, "run", "a", "success", "1", "result")
    for rowid in (4, 9):
        execute(
            path,
            "INSERT INTO logs (rowid, run_id, log) VALUES (?, 'run', json_object('content', ?))",
            rowid,
            f"log {rowid}",
        )
    before = dump(path)
    assert needs_upgrade(path)
    upgrade(path)

    assert dump(backup) == before
    assert execute(path, "PRAGMA user_version") == [(ALEMBIC_USER_VERSION,)]
    logs = RunStore(path).get_logs("run")
    assert [(log["seq"], log["content"]) for log in logs] == [
        (4, "log 4"),
        (9, "log 9"),
    ]
    task = TaskStore(path).get_task("a")
    assert task and task["status"] == TaskStatus.SUCCESS
    assert execute(path, "PRAGMA integrity_check") == [("ok",)]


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


def test_migrate_command_upgrades_and_the_api_refuses_until_then(latest, backup):
    env = {
        **os.environ,
        "DATABASE_PATH": str(latest),
        "LOOM_CODE_ENV_FILE": os.devnull,
        "LOOM_CODE_API_TOKEN": "x" * 32,
    }
    api = subprocess.run(
        [sys.executable, "-c", "from loom_code.api import api; api()"],
        check=False,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert api.returncode != 0
    assert "Run `main db migrate` first" in api.stderr

    migrate = [sys.executable, "-m", "loom_code.main", "db", "migrate"]
    subprocess.run(migrate, env=env, stdin=subprocess.DEVNULL, check=True, timeout=60)
    assert not needs_upgrade(latest)
    assert backup.exists()
