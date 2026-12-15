import logging
import uuid

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from ..db.orm import now
from ..db.store import BaseStore, Row, rows_changed
from ..security.encryption import DecryptionError, SecretCipher
from .db_models import ApiIntegrationRow
from .dto import ApiIntegration, NewApiIntegration

logger = logging.getLogger(__name__)


class DuplicateNameError(Exception):
    pass


class ApiIntegrationStore(BaseStore):
    """Stores the user's API integrations, with their secrets encrypted."""

    def __init__(self, path, cipher: SecretCipher):
        super().__init__(path)
        self._cipher = cipher

    def list_integrations(self) -> list[Row]:
        """Sorted by name, without their secrets."""
        with self._session() as session:
            rows = session.execute(
                select(
                    ApiIntegrationRow.id,
                    ApiIntegrationRow.name,
                    ApiIntegrationRow.description,
                    ApiIntegrationRow.auth_method,
                    ApiIntegrationRow.base_url,
                    ApiIntegrationRow.created_at,
                    ApiIntegrationRow.updated_at,
                ).order_by(ApiIntegrationRow.name)
            ).mappings()
            return [dict(row) for row in rows]

    def list_with_secrets(self) -> list[ApiIntegration]:
        """Sorted by name. Leaves out those whose secret can't be decrypted."""
        with self._session() as session:
            rows = session.scalars(
                select(ApiIntegrationRow).order_by(ApiIntegrationRow.name)
            ).all()
        integrations = []
        for row in rows:
            try:
                secret = self._cipher.decrypt(row.secret)
            except DecryptionError:
                logger.warning("Could not decrypt %s, add it again", row.name)
                continue
            integrations.append(
                ApiIntegration(
                    name=row.name,
                    description=row.description,
                    auth_method=row.auth_method,  # ty: ignore[invalid-argument-type]
                    base_url=row.base_url,
                    secret=secret,
                )
            )
        return integrations

    def create(self, integration: NewApiIntegration) -> Row:
        """Raises DuplicateNameError if another one has its name."""
        time = now()
        row = ApiIntegrationRow(
            id=str(uuid.uuid4()),
            name=integration.name,
            description=integration.description,
            auth_method=integration.auth_method,
            base_url=integration.base_url,
            secret=self._cipher.encrypt(integration.secret),
            created_at=time,
            updated_at=time,
        )
        try:
            with self._session() as session:
                session.add(row)
        except IntegrityError as e:
            raise DuplicateNameError from e
        return {
            column: getattr(row, column)
            for column in (
                "id",
                "name",
                "description",
                "auth_method",
                "base_url",
                "created_at",
                "updated_at",
            )
        }

    def delete(self, integration_id: str) -> bool:
        """Returns False if it doesn't exist."""
        with self._session() as session:
            statement = delete(ApiIntegrationRow).where(
                ApiIntegrationRow.id == integration_id
            )
            return rows_changed(session, statement) > 0
