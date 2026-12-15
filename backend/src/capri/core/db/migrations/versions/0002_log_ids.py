"""Gives logs a primary key, which the ORM needs. It's their rowid, so their order and
`seq` don't change.

Revision ID: 0002_log_ids
Revises: 0001_baseline
"""

from alembic import op

revision = "0002_log_ids"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        "CREATE TABLE new_logs (id INTEGER PRIMARY KEY, run_id TEXT NOT NULL,"
        " log TEXT NOT NULL CHECK (json_valid(log)))"
    )
    op.execute(
        "INSERT INTO new_logs (id, run_id, log) SELECT rowid, run_id, log FROM logs"
    )
    op.execute("DROP TABLE logs")
    op.execute("ALTER TABLE new_logs RENAME TO logs")
    op.execute("CREATE INDEX logs_run_id ON logs (run_id)")


def downgrade():
    raise NotImplementedError
