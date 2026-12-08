import re
from dataclasses import dataclass
from uuid import uuid4

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from ..db.orm import now, rowid
from ..db.store import BaseStore, rows_changed
from .base import IntegrationStatus
from .db_models import InstanceRow
from .dto import InstanceSettings


class NameTakenError(Exception):
    pass


def get_slug(name: str) -> str:
    """The part of its tools' names that comes from an instance's name."""
    return re.sub(r"[ _-]+", "_", name.lower()).strip("_")


@dataclass(frozen=True)
class Instance:
    id: str
    integration_id: str
    name: str
    status: IntegrationStatus
    secrets: dict[str, str]
    static: dict[str, str]

    @property
    def slug(self) -> str:
        return get_slug(self.name)


class InstanceStore(BaseStore):
    """Stores the instances of integrations. It only has the names of their secrets and
    variables, not their values."""

    def list_instances(self) -> list[Instance]:
        """Oldest first."""
        with self._session() as session:
            rows = session.scalars(
                select(InstanceRow).order_by(InstanceRow.created_at, rowid(InstanceRow))
            ).all()
        return [
            Instance(
                row.id,
                row.integration_id,
                row.name,
                IntegrationStatus(row.status),
                row.secrets,
                row.static,
            )
            for row in rows
        ]

    def create(self, integration_id: str, settings: InstanceSettings) -> str:
        """Raises NameTakenError if its tools would have another instance's names."""
        instance_id = str(uuid4())
        time = now()
        try:
            with self._session() as session:
                session.add(
                    InstanceRow(
                        id=instance_id,
                        integration_id=integration_id,
                        created_at=time,
                        updated_at=time,
                        **_to_row(settings),
                    )
                )
        except IntegrityError as e:
            raise NameTakenError from e
        return instance_id

    def update(self, instance_id: str, settings: InstanceSettings) -> bool:
        """Returns False if it doesn't exist. Raises NameTakenError, like create."""
        statement = (
            update(InstanceRow)
            .where(InstanceRow.id == instance_id)
            .values(**_to_row(settings), updated_at=now())
        )
        try:
            with self._session() as session:
                return rows_changed(session, statement) > 0
        except IntegrityError as e:
            raise NameTakenError from e

    def delete(self, instance_id: str) -> bool:
        """Returns False if it doesn't exist."""
        with self._session() as session:
            statement = delete(InstanceRow).where(InstanceRow.id == instance_id)
            return rows_changed(session, statement) > 0


def _to_row(settings: InstanceSettings) -> dict:
    return {
        "name": settings.name,
        "slug": get_slug(settings.name),
        "status": settings.status,
        "secrets": settings.secrets,
        "static": settings.static,
    }
