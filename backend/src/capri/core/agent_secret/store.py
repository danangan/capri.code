import logging
import uuid

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from ..db.orm import now
from ..db.store import BaseStore, Row, rows_changed
from ..security.encryption import DecryptionError, SecretCipher
from .db_models import AgentSecretRow
from .dto import AgentSecretUpdate, NewAgentSecret

logger = logging.getLogger(__name__)

_PUBLIC = (
    AgentSecretRow.id,
    AgentSecretRow.name,
    AgentSecretRow.description,
    AgentSecretRow.created_at,
    AgentSecretRow.updated_at,
)


class DuplicateNameError(Exception):
    """Another secret already has the name."""


class AgentSecretStore(BaseStore):
    """With their values encrypted."""

    def __init__(self, path, cipher: SecretCipher):
        super().__init__(path)
        self._cipher = cipher

    def list_secrets(self) -> list[Row]:
        """Sorted by name, without their values."""
        with self._session() as session:
            rows = session.execute(select(*_PUBLIC).order_by(AgentSecretRow.name))
            return [dict(row) for row in rows.mappings()]

    def get_secret(self, secret_id: str) -> Row | None:
        """Without its value."""
        with self._session() as session:
            row = (
                session.execute(select(*_PUBLIC).where(AgentSecretRow.id == secret_id))
                .mappings()
                .first()
            )
            return dict(row) if row else None

    def create(self, secret: NewAgentSecret) -> Row:
        time = now()
        secret_id = str(uuid.uuid4())
        try:
            with self._session() as session:
                session.add(
                    AgentSecretRow(
                        id=secret_id,
                        name=secret.name,
                        description=secret.description,
                        value=self._cipher.encrypt(secret.value),
                        created_at=time,
                        updated_at=time,
                    )
                )
        except IntegrityError as e:
            raise DuplicateNameError from e
        return {
            "id": secret_id,
            "name": secret.name,
            "description": secret.description,
            "created_at": time,
            "updated_at": time,
        }

    def update(self, secret_id: str, change: AgentSecretUpdate) -> Row | None:
        """Changes the name, the description, and the value if it has one. None if the
        secret doesn't exist."""
        values = {
            "name": change.name,
            "description": change.description,
            "updated_at": now(),
        }
        if change.value is not None:
            values["value"] = self._cipher.encrypt(change.value)
        statement = update(AgentSecretRow).where(AgentSecretRow.id == secret_id)
        try:
            with self._session() as session:
                if not rows_changed(session, statement.values(values)):
                    return None
        except IntegrityError as e:
            raise DuplicateNameError from e
        return self.get_secret(secret_id)

    def delete(self, secret_id: str) -> bool:
        """False if it doesn't exist."""
        with self._session() as session:
            return (
                rows_changed(
                    session,
                    delete(AgentSecretRow).where(AgentSecretRow.id == secret_id),
                )
                > 0
            )

    def list_with_values(self) -> list[NewAgentSecret]:
        """Sorted by name, with their values. Leaves out those whose value can't be
        decrypted."""
        with self._session() as session:
            rows = session.scalars(
                select(AgentSecretRow).order_by(AgentSecretRow.name)
            ).all()
        secrets = []
        for row in rows:
            try:
                value = self._cipher.decrypt(row.value)
            except DecryptionError:
                logger.warning(
                    "Could not decrypt the secret %s, enter its value again in Settings",
                    row.name,
                )
                continue
            secrets.append(
                NewAgentSecret(name=row.name, description=row.description, value=value)
            )
        return secrets
