from datetime import datetime, timedelta

from sqlalchemy import text

from ..db.store import BaseStore
from .dto import DayUsage

# (table, the column whose day a row counts on, whether it's a task's)
# A run's usage is saved while it runs, and a chat's as its replies go, so each counts
# on the day it started.
_SOURCES = (("runs", "started_at", True), ("chats", "created_at", False))


def day_text(day: datetime) -> str:
    """The app saves UTC dates, so the days are UTC days."""
    return day.strftime("%Y-%m-%d")


class UsageStore(BaseStore):
    """Reads the tokens the runs and the chats used. Read-only."""

    def day_totals(self, last: datetime, days: int) -> dict[str, DayUsage]:
        """Each day's tokens by YYYY-MM-DD, from the first of the last `days` to `last`.
        A day with nothing in it has no entry."""
        totals: dict[str, DayUsage] = {}
        start = day_text(last - timedelta(days=days - 1))
        end = day_text(last)
        with self._session() as session:
            for table, column, is_task in _SOURCES:
                # Every format the app saves starts with the day, so this reads the
                # column's index
                day = f"substr({column}, 1, 10)"
                rows = session.execute(
                    text(
                        f"SELECT {day} AS date, SUM(input_tokens), SUM(output_tokens)"
                        f" FROM {table} WHERE {day} BETWEEN :start AND :end"
                        " GROUP BY date ORDER BY date"
                    ),
                    {"start": start, "end": end},
                )
                for date, input_tokens, output_tokens in rows:
                    total = totals.setdefault(date, DayUsage(date))
                    total.input_tokens += input_tokens
                    total.output_tokens += output_tokens
                    if is_task:
                        total.task_tokens += input_tokens + output_tokens
                        total.task_input_tokens += input_tokens
                        total.task_output_tokens += output_tokens
                    else:
                        total.chat_tokens += input_tokens + output_tokens
                        total.chat_input_tokens += input_tokens
                        total.chat_output_tokens += output_tokens
        return totals

    def total_tokens(self) -> int:
        """Every token used so far, whatever the day."""
        with self._session() as session:
            return sum(
                session.execute(
                    text(
                        "SELECT COALESCE(SUM(input_tokens), 0)"
                        f" + COALESCE(SUM(output_tokens), 0) FROM {table}"
                    )
                ).scalar_one()
                for table, _, _ in _SOURCES
            )
