"""The tables at the last version before Alembic.

Revision ID: 0001_baseline
Revises:
"""

from alembic import op

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None

STATEMENTS = [
    """CREATE TABLE IF NOT EXISTS system_data (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        created_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS user_config (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        config TEXT NOT NULL CHECK (json_valid(config)),
        updated_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS variables (
        name TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        secret INTEGER NOT NULL CHECK (secret IN (0, 1)),
        updated_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS integration_instances (
        id TEXT PRIMARY KEY,
        integration_id TEXT NOT NULL,
        name TEXT NOT NULL,
        slug TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('enabled', 'disabled')),
        secrets TEXT NOT NULL CHECK (json_valid(secrets)),
        static TEXT NOT NULL CHECK (json_valid(static)),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE (integration_id, slug)
    )""",
    """CREATE TABLE IF NOT EXISTS skills (
        name TEXT PRIMARY KEY,
        description TEXT NOT NULL,
        content TEXT NOT NULL,
        source TEXT NOT NULL, -- The file or URL it's from
        enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
        updated_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS tasks (
        id TEXT PRIMARY KEY,
        title TEXT,
        instruction TEXT NOT NULL,
        system_prompt TEXT, -- NULL for the default
        repo TEXT,
        repos TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(repos)),
        base_branch TEXT, -- NULL without a repo
        model TEXT,
        timeout_minutes INTEGER NOT NULL DEFAULT 15 CHECK (timeout_minutes > 0),
        queued INTEGER NOT NULL CHECK (queued IN (0, 1)),
        schedule TEXT, -- Cron, or NULL for a one-time task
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
    "CREATE INDEX IF NOT EXISTS runs_task_id ON runs (task_id, started_at)",
    # Each task can only have one unfinished run
    """CREATE UNIQUE INDEX IF NOT EXISTS runs_unfinished
        ON runs (task_id) WHERE status IN ('running', 'cancelling')""",
    # One row per log entry, in rowid order
    """CREATE TABLE IF NOT EXISTS logs (
        run_id TEXT NOT NULL,
        log TEXT NOT NULL CHECK (json_valid(log))
    )""",
    "CREATE INDEX IF NOT EXISTS logs_run_id ON logs (run_id)",
    """CREATE TABLE IF NOT EXISTS chats (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        repo TEXT,
        repos TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(repos)),
        base_branch TEXT,
        model TEXT NOT NULL,
        history TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(history)),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS chat_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        chat_id TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
        content TEXT NOT NULL,
        status TEXT NOT NULL,
        steps TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(steps)),
        in_history INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS chat_messages_chat_id ON chat_messages (chat_id)",
    # Each chat can only have one unfinished reply
    """CREATE UNIQUE INDEX IF NOT EXISTS chat_messages_unfinished
        ON chat_messages (chat_id) WHERE status IN ('pending', 'running', 'cancelling')""",
]


def upgrade():
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade():
    raise NotImplementedError
