from collections.abc import Generator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, TypedDict, cast

from sqlalchemy import ColumnElement, CursorResult, Executable, Select, func
from sqlalchemy.orm import Session, sessionmaker

from .engine import create_sqlite_engine
from .schema import open_schema

Row = dict[str, Any]
"""A row as column name -> value."""


class Page[T](TypedDict):
    items: list[T]
    total: int
    """Of every matching item, not only this page's."""


class BaseStore:
    """Opens the DB at `path`, and creates its tables if it's new.

    Use _session to read, or to write when its first statement writes. Anything
    that reads and then writes uses _transaction: SQLite can't wait for another
    process to finish writing once a deferred transaction has read, and fails at
    once."""

    def __init__(self, path: Path):
        self._path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        engine = create_sqlite_engine(path)
        open_schema(engine, path)
        # user_config has secrets. SQLite gives its journal the same permissions.
        path.chmod(0o600)
        self._sessions = sessionmaker(engine, expire_on_commit=False)
        self._immediate_sessions = sessionmaker(
            engine.execution_options(immediate=True), expire_on_commit=False
        )

    @contextmanager
    def _session(self) -> Generator[Session]:
        """Commits at the end, or rolls back if it raises."""
        with self._sessions.begin() as session:
            yield session

    @contextmanager
    def _transaction(self) -> Generator[Session]:
        """Locks the DB first, so what it reads can't change before it writes."""
        with self._immediate_sessions.begin() as session:
            yield session

    def _get_page(
        self,
        query: Select,
        order: Sequence[ColumnElement],
        limit: int,
        offset: int,
    ) -> Page[Row]:
        """Returns a page of rows, and the total number of rows."""
        count = query.with_only_columns(func.count(), maintain_column_froms=True)
        # Both queries have to see the same rows
        with self._session() as session:
            rows = session.execute(query.order_by(*order).limit(limit).offset(offset))
            items = [dict(row) for row in rows.mappings()]
            total = session.execute(count).scalar_one()
        return {"items": items, "total": total}


def rows_changed(session: Session, statement: Executable) -> int:
    """Runs an UPDATE or DELETE without loading the rows it changes."""
    options = {"synchronize_session": False}
    result = session.execute(statement, execution_options=options)
    return cast(CursorResult, result).rowcount
