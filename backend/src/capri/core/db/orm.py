import json
from datetime import UTC, datetime
from typing import Any, ClassVar

from sqlalchemy import (
    Boolean,
    ColumnElement,
    Text,
    func,
    literal_column,
    or_,
    true,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.types import TypeDecorator


class JSONText(TypeDecorator):
    """JSON stored as TEXT, which the tables check with json_valid."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else json.dumps(value)

    def process_result_value(self, value, dialect):
        return None if value is None else json.loads(value)


class Base(DeclarativeBase):
    # SQLite stores bools as 0 and 1. The tables have their own CHECK constraints.
    type_annotation_map: ClassVar[dict[Any, Any]] = {
        str: Text,
        bool: Boolean(create_constraint=False),
    }


def to_text(time: datetime) -> str:
    """`time` must be in UTC."""
    # Fixed width, so timestamps sort correctly as text
    return time.isoformat(timespec="microseconds")


def now() -> str:
    return to_text(datetime.now(UTC))


def rowid(model: type[Base]) -> ColumnElement:
    """The order rows were added in, for tables without an INTEGER PRIMARY KEY."""
    return literal_column(f"{model.__tablename__}.rowid")


def contains(search: str, *columns) -> ColumnElement:
    """Whether any of the columns contains `search`, ignoring case. Empty text matches
    every row."""
    if not search:
        return true()
    lower = search.lower()
    return or_(
        *(func.instr(func.lower(func.coalesce(c, "")), lower) > 0 for c in columns)
    )
