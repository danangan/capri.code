"""Replaces integration instances and variables with API integrations.

Revision ID: 0004_api_integrations
Revises: 0003_task_disabled
"""

from alembic import op

revision = "0004_api_integrations"
down_revision = "0003_task_disabled"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("DROP TABLE integration_instances")
    op.execute("DROP TABLE variables")
    op.execute(
        """CREATE TABLE api_integrations (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL UNIQUE,
        description TEXT NOT NULL,
        auth_method TEXT NOT NULL CHECK (auth_method IN ('bearer_token')),
        base_url TEXT NOT NULL,
        secret TEXT NOT NULL, -- Encrypted
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )"""
    )


def downgrade():
    raise NotImplementedError
