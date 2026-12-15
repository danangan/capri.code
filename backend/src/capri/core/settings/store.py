import json
import logging
from datetime import datetime, timedelta
from pathlib import Path

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert

from ..db.orm import now
from ..db.store import BaseStore
from ..db.system_data import SystemDataStore
from ..security.encryption import DecryptionError, SecretCipher, load_or_create_key
from . import providers
from .db_models import UserConfigRow
from .dto import (
    AgentConfig,
    GitHubConfig,
    LLMConfig,
    LLMProvider,
    QuitWarningConfig,
    SandboxConfig,
    UpdaterConfig,
    UserConfig,
    WorkerConfig,
)

logger = logging.getLogger(__name__)

# Section -> its encrypted fields
SECRET_FIELDS = {"llm": ("api_key",), "github": ("api_token",)}

UPDATER_CHECK_INTERVAL = timedelta(hours=24)


class NotConfiguredError(Exception):
    pass


class UserConfigStore(BaseStore):
    """Stores the user's settings as JSON in a single row, with secrets encrypted. The
    JSON matches backend-go's."""

    def __init__(self, path: Path, cipher: SecretCipher):
        super().__init__(path)
        self._cipher = cipher

    def get(self) -> UserConfig:
        """Leaves out sections whose secret can't be decrypted, or that are no longer valid,
        so they can be re-entered."""
        config = self._read()
        saved_providers = config.pop(providers.SECTION, None)
        for section, fields in SECRET_FIELDS.items():
            if not isinstance(config.get(section), dict):
                continue
            for field in fields:
                if not config[section].get(field):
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
        user_config = UserConfig.model_validate(config)
        user_config.providers = self._decode_providers(saved_providers)
        return user_config

    def get_llm(self) -> LLMConfig:
        if (llm := self.get().llm) is None:
            raise NotConfiguredError("Set up the LLM server in Settings")
        return llm

    def get_providers(self) -> list[LLMProvider]:
        """Every provider whose key can be decrypted."""
        return self._decode_providers(self._read().get(providers.SECTION))

    def get_github(self) -> GitHubConfig:
        if (github := self.get().github) is None:
            raise NotConfiguredError("Set up GitHub in Settings")
        return github

    def signature_ids(self) -> bool:
        """Whether a pull request's signature has the task, run or chat id lines. On
        unless the user turned it off, including for a GitHub section saved before the
        setting existed."""
        github = self.get().github
        return github is None or github.signature_ids is not False

    def save_llm(self, llm: LLMConfig):
        self._save("llm", llm)

    def save_providers(self, saved: list[LLMProvider]):
        values = [
            provider.model_dump()
            | {"api_key": self._cipher.encrypt(provider.api_key.get_secret_value())}
            for provider in saved
        ]
        self._save_section(providers.SECTION, values)

    def save_github(self, github: GitHubConfig):
        self._save("github", github)

    def save_sandbox(self, sandbox: SandboxConfig):
        self._save("sandbox", sandbox)

    def save_agent(self, agent: AgentConfig):
        self._save("agent", agent)

    def save_worker(self, worker: WorkerConfig):
        self._save("worker", worker)

    def save_updater(self, updater: UpdaterConfig):
        self._save("updater", updater)

    def save_quit_warning(self, quit_warning: QuitWarningConfig):
        self._save("quit_warning", quit_warning)

    def claim_updater_check(self, at: datetime) -> bool:
        """Makes one caller responsible for the next check, even if it fails. The 24
        hours are from when a check starts, not from a release's age."""
        with self._transaction() as session:
            config = session.scalar(select(UserConfigRow.config)) or {}
            # A database from before the setting existed opts in, but a saved updater
            # section, including enabled=false, is left alone
            try:
                updater = UpdaterConfig.model_validate(config.get("updater", {}))
            except ValidationError:
                updater = UpdaterConfig()
            last = updater.last_checked_at
            if not updater.enabled or (last and at - last < UPDATER_CHECK_INTERVAL):
                return False
            updater.last_checked_at = at
            self._upsert(session, "updater", updater.model_dump(mode="json"))
        return True

    def _decode_providers(self, saved) -> list[LLMProvider]:
        """Leaves out a provider that can't be decrypted or is no longer valid, so it
        can be entered again."""
        if saved is None:
            return []
        if not isinstance(saved, list):
            logger.warning("Dropped invalid LLM providers, enter them again")
            return []
        decoded = []
        for provider in saved:
            name = provider.get("name") if isinstance(provider, dict) else None
            try:
                key = self._cipher.decrypt(provider.get("api_key") or "")
            except AttributeError, DecryptionError:
                key = ""
            if not key:
                logger.warning(
                    "Could not decrypt an LLM provider's key, enter it again in"
                    " Settings (provider %s)",
                    name,
                )
                continue
            api_url = provider.get("api_url", "")
            provider_type = provider.get("type") or providers.type_for(api_url)
            if not (
                isinstance(name, str)
                and providers.valid_name(name)
                and providers.valid_type(provider_type)
                and providers.valid_api_url(api_url)
            ):
                logger.warning(
                    "Dropped an invalid LLM provider (%s), enter it again", name
                )
                continue
            decoded.append(
                LLMProvider(name=name, type=provider_type, api_url=api_url, api_key=key)
            )
        return decoded

    def _read(self) -> dict:
        with self._session() as session:
            return session.scalar(select(UserConfigRow.config)) or {}

    def _save(self, section: str, config: BaseModel):
        values = config.model_dump(mode="json")
        for field in SECRET_FIELDS.get(section, ()):
            if values[field] is not None:
                secret = getattr(config, field).get_secret_value()
                values[field] = self._cipher.encrypt(secret)
        self._save_section(section, values)

    def _save_section(self, section: str, values):
        # One statement, so saving one section can't overwrite a change to another
        with self._session() as session:
            self._upsert(session, section, values)

    @staticmethod
    def _upsert(session, section: str, values):
        path, section_json, time = f"$.{section}", json.dumps(values), now()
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
