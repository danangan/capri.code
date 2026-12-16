from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import delete
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Mapped, mapped_column

from .orm import Base, to_text
from .store import BaseStore


class CacheRow(Base):
    """System-wide: any store can keep results here that are worth keeping a while."""

    __tablename__ = "cache"

    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[str]
    expires_at: Mapped[str]


class CacheStore(BaseStore):
    """Entries past their expiry count as missing, so the caller recomputes them."""

    now: Callable[[], datetime] = staticmethod(lambda: datetime.now(UTC))

    def get(self, key: str) -> str | None:
        with self._session() as session:
            row = session.get(CacheRow, key)
            if row is None:
                return None
            if row.expires_at <= to_text(self.now()):
                # So the table doesn't fill up with dead keys
                session.execute(delete(CacheRow).where(CacheRow.key == key))
                return None
            return row.value

    def set(self, key: str, value: str, expires_at: str):
        statement = insert(CacheRow).values(key=key, value=value, expires_at=expires_at)
        with self._session() as session:
            session.execute(
                statement.on_conflict_do_update(
                    index_elements=["key"],
                    set_={
                        "value": statement.excluded.value,
                        "expires_at": statement.excluded.expires_at,
                    },
                )
            )

    def delete(self, key: str):
        with self._session() as session:
            session.execute(delete(CacheRow).where(CacheRow.key == key))

    def clean_expired(self):
        with self._session() as session:
            session.execute(
                delete(CacheRow).where(CacheRow.expires_at <= to_text(self.now()))
            )
