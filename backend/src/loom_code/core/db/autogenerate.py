"""How `alembic revision --autogenerate` compares the tables with a database. Without
these, it would rebuild tables for differences that are only in how SQLite reports
them."""

from alembic.operations.ops import AlterColumnOp, MigrationScript, ModifyTableOps
from sqlalchemy import Boolean, Integer

from .metadata import metadata


def compare_type(
    context, inspected_column, metadata_column, inspected_type, metadata_type
):
    # The tables store bools as INTEGER
    if isinstance(metadata_type, Boolean) and isinstance(inspected_type, Integer):
        return False
    return None


def ignore_nullable_primary_keys(context, revision, directives: list[MigrationScript]):
    """SQLite reports a primary key without NOT NULL as nullable, but the app never
    stores NULL in one."""
    for script in directives:
        if script.upgrade_ops is None:
            continue
        for table_ops in script.upgrade_ops.ops:
            if isinstance(table_ops, ModifyTableOps):
                table_ops.ops = [
                    op for op in table_ops.ops if not _is_primary_key_nullable(op)
                ]
        script.upgrade_ops.ops = [
            ops
            for ops in script.upgrade_ops.ops
            if not (isinstance(ops, ModifyTableOps) and not ops.ops)
        ]


def _is_primary_key_nullable(op) -> bool:
    if not isinstance(op, AlterColumnOp) or op.modify_nullable is None:
        return False
    column = metadata.tables[op.table_name].c[op.column_name]
    only_nullable = (
        op.modify_type is None
        and op.modify_server_default is False
        and op.modify_comment is False
        and op.modify_name is None
    )
    return column.primary_key and only_nullable
