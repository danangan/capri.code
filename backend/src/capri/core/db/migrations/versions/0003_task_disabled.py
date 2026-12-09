"""Lets a scheduled task be disabled.

Revision ID: 0003_task_disabled
Revises: 0002_log_ids
"""

from alembic import op

revision = "0003_task_disabled"
down_revision = "0002_log_ids"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        "ALTER TABLE tasks ADD COLUMN disabled INTEGER NOT NULL DEFAULT 0"
        " CHECK (disabled IN (0, 1))"
    )


def downgrade():
    raise NotImplementedError
