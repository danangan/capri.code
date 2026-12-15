import logging
import re

from ..db.store import Row
from .dto import AgentSecretUpdate, NewAgentSecret, SecretEnv, SecretMeta
from .store import AgentSecretStore, DuplicateNameError

__all__ = ["AgentSecretNotFoundError", "AgentSecretService", "DuplicateNameError"]

logger = logging.getLogger(__name__)

SHELL_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")
"""A name a shell sets. The API takes a wider one, which an import or an older version
may have saved."""


class AgentSecretNotFoundError(Exception):
    pass


class AgentSecretService:
    def __init__(self, store: AgentSecretStore):
        self._store = store

    def list_secrets(self) -> list[Row]:
        """Sorted by name, without their values."""
        return self._store.list_secrets()

    def environment(self) -> list[SecretEnv]:
        """The secrets as the agent's sandbox gets them. A name the shell can't set is
        left out."""
        environment = []
        for secret in self._store.list_with_values():
            if not SHELL_NAME.fullmatch(secret.name):
                logger.warning(
                    "Leaving out the secret %s, since a shell can't set that name",
                    secret.name,
                )
                continue
            environment.append(SecretEnv(name=secret.name, value=secret.value))
        return environment

    def metas(self) -> list[SecretMeta]:
        """The saved secrets for the agent's list_secrets, without their values."""
        names = {secret.name for secret in self.environment()}
        return [
            SecretMeta(row["name"], row["description"], row["name"] in names)
            for row in self.list_secrets()
        ]

    def create(self, secret: NewAgentSecret) -> Row:
        """Raises DuplicateNameError if another one has its name."""
        return self._store.create(secret)

    def update(self, secret_id: str, change: AgentSecretUpdate) -> Row:
        if (updated := self._store.update(secret_id, change)) is None:
            raise AgentSecretNotFoundError
        return updated

    def delete(self, secret_id: str):
        if not self._store.delete(secret_id):
            raise AgentSecretNotFoundError
