"""Lets an interrupted run continue where it stopped.

Revision ID: 0005_run_interruptions
Revises: 0004_api_integrations
"""

from alembic import op

revision = "0005_run_interruptions"
down_revision = "0004_api_integrations"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE runs ADD COLUMN history TEXT CHECK (json_valid(history))")
    op.execute("ALTER TABLE runs ADD COLUMN interruptions INTEGER NOT NULL DEFAULT 0")
    op.execute("DROP INDEX runs_unfinished")
    op.execute(
        """CREATE UNIQUE INDEX runs_unfinished ON runs (task_id)
        WHERE status IN ('running', 'cancelling', 'interrupted')"""
    )


def downgrade():
    raise NotImplementedError
