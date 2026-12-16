from ..db.store import Row
from .dto import ApiIntegration, NewApiIntegration
from .store import ApiIntegrationStore, DuplicateNameError

__all__ = ["ApiIntegrationNotFoundError", "ApiIntegrationService", "DuplicateNameError"]


class ApiIntegrationNotFoundError(Exception):
    pass


class ApiIntegrationService:
    def __init__(self, store: ApiIntegrationStore):
        self._store = store

    def list_integrations(self) -> list[Row]:
        """Sorted by name, without their secrets."""
        return self._store.list_integrations()

    def list_for_agent(self) -> list[ApiIntegration]:
        """With their secrets, for the agent's tools."""
        return self._store.list_with_secrets()

    def create(self, integration: NewApiIntegration) -> Row:
        """Raises DuplicateNameError if another one has its name."""
        return self._store.create(integration)

    def delete(self, integration_id: str):
        if not self._store.delete(integration_id):
            raise ApiIntegrationNotFoundError
