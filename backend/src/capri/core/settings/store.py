import json
import logging
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert

from ..db.orm import now
from ..db.store import BaseStore
from ..db.system_data import SystemDataStore
from ..security.encryption import DecryptionError, SecretCipher, load_or_create_key
from .db_models import UserConfigRow
from .dto import AgentConfig, GitHubConfig, LLMConfig, SandboxConfig, UserConfig

logger = logging.getLogger(__name__)

# Section -> its encrypted fields
SECRET_FIELDS = {"llm": ("api_key",), "github": ("api_token",)}


class NotConfiguredError(Exception):
    pass


class UserConfigStore(BaseStore):
    """Stores the user's settings as JSON in a single row, with secrets encrypted."""

    def __init__(self, path: Path, cipher: SecretCipher):
        super().__init__(path)
        self._cipher = cipher

    def get(self) -> UserConfig:
        """Leaves out sections whose secret can't be decrypted, or that are no longer valid,
        such as a GitHub App, so they can be re-entered."""
        with self._session() as session:
            config = session.scalar(select(UserConfigRow.config)) or {}
        for section, fields in SECRET_FIELDS.items():
            if section not in config:
                continue
            for field in fields:
                if config[section].get(field) is None:
                    continue
                try:
                    config[section][field] = self._cipher.decrypt(
                        config[section][field]
                    )
                except DecryptionError:
                    logger.warning(
                        "Could not decrypt %s.%s, enter it again in Settings",
                        section,
                        field,
                    )
                    del config[section]
                    break
        for section in list(config):
            try:
                UserConfig.model_validate({section: config[section]})
            except ValidationError:
                logger.warning("Dropped invalid %s settings, enter them again", section)
                del config[section]
        return UserConfig.model_validate(config)

    def get_llm(self) -> LLMConfig:
        if (llm := self.get().llm) is None:
            raise NotConfiguredError("Set up the LLM server in Settings")
        return llm

    def get_github(self) -> GitHubConfig:
        if (github := self.get().github) is None:
            raise NotConfiguredError("Set up GitHub in Settings")
        return github

    def save_llm(self, llm: LLMConfig):
        self._save("llm", llm)

    def save_github(self, github: GitHubConfig):
        self._save("github", github)

    def save_sandbox(self, sandbox: SandboxConfig):
        self._save("sandbox", sandbox)

    def save_agent(self, agent: AgentConfig):
        self._save("agent", agent)

    def _save(
        self,
        section: str,
        config: LLMConfig | GitHubConfig | SandboxConfig | AgentConfig,
    ):
        values = config.model_dump()
        for field in SECRET_FIELDS.get(section, ()):
            if values[field] is not None:
                values[field] = self._cipher.encrypt(values[field].get_secret_value())
        # One statement, so saving one section can't overwrite a change to another
        path, section_json, time = f"$.{section}", json.dumps(values), now()
        with self._session() as session:
            statement = insert(UserConfigRow).values(
                id=1,
                config=func.json_set("{}", path, func.json(section_json)),
                updated_at=time,
            )
            session.execute(
                statement.on_conflict_do_update(
                    index_elements=[UserConfigRow.id],
                    set_={
                        "config": func.json_set(
                            UserConfigRow.config, path, func.json(section_json)
                        ),
                        "updated_at": time,
                    },
                )
            )


def open_cipher(database_path: Path) -> SecretCipher:
    """Creates the salt and the key file, next to the DB, the first time it runs."""
    salt = SystemDataStore(database_path).get_or_create_salt()
    key = load_or_create_key(database_path.with_suffix(".key"))
    return SecretCipher(key, salt)


def open_user_config_store(database_path: Path) -> UserConfigStore:
    return UserConfigStore(database_path, open_cipher(database_path))
