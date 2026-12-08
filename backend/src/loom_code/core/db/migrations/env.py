"""Runs in the transaction of schema.migrate's connection or, from the alembic
command, on the database alembic.ini names."""

from pathlib import Path

from alembic import context

if connection := context.config.attributes.get("connection"):
    context.configure(connection=connection)
    context.run_migrations()
else:
    # Only for the alembic command, so the packaged app doesn't need them
    from loom_code.core.db.autogenerate import (
        compare_type,
        ignore_nullable_primary_keys,
    )
    from loom_code.core.db.engine import create_sqlite_engine
    from loom_code.core.db.metadata import metadata

    path = Path(context.config.get_main_option("database_path") or "")
    with create_sqlite_engine(path).connect() as connection:
        connection.execution_options(immediate=True)
        with connection.begin():
            # Batch mode rebuilds tables for changes SQLite's ALTER TABLE can't make
            context.configure(
                connection=connection,
                target_metadata=metadata,
                render_as_batch=True,
                compare_type=compare_type,
                process_revision_directives=ignore_nullable_primary_keys,
            )
            context.run_migrations()
