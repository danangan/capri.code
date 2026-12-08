import secrets

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Mapped, mapped_column

from .orm import Base, now
from .store import BaseStore

SALT_BYTES = 32


class SystemData(Base):
    __tablename__ = "system_data"

    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[str]
    created_at: Mapped[str]


class SystemDataStore(BaseStore):
    """Stores data the app generates for itself."""

    def get_or_create_salt(self) -> bytes:
        with self._session() as session:
            # The API and worker can both get here, so the first one to insert wins
            session.execute(
                insert(SystemData)
                .values(
                    key="salt", value=secrets.token_hex(SALT_BYTES), created_at=now()
                )
                .on_conflict_do_nothing(index_elements=["key"])
            )
            value = session.scalar(
                select(SystemData.value).where(SystemData.key == "salt")
            )
        assert value
        return bytes.fromhex(value)
