from datetime import UTC, datetime

from pydantic import ValidationError

from . import providers
from .dto import (
    AgentConfig,
    GitHubConfig,
    GitHubConfigUpdate,
    LLMConfig,
    LLMConfigUpdate,
    LLMProvider,
    LLMProviderUpdate,
    QuitWarningConfig,
    SandboxConfig,
    UpdaterConfig,
    UserConfig,
    WorkerConfig,
)
from .store import UserConfigStore

INVALID_TYPE = "The type must be openai, anthropic or opencode-go"
INVALID_URL = "The API URL must be an http or https URL"
NO_PROVIDER = "No provider has that label"


class SettingsError(Exception):
    """The change is incomplete. The message says what's missing."""


class NotFoundError(Exception):
    pass


class SettingsService:
    def __init__(self, user_config_store: UserConfigStore):
        self._user_config_store = user_config_store

    def get_config(self) -> UserConfig:
        return self._user_config_store.get()

    def update_llm(self, update: LLMConfigUpdate):
        if update.api_key is not None:
            self._user_config_store.save_llm(
                LLMConfig(api_url=update.api_url, api_key=update.api_key)
            )
            return
        # Reusing the key for a new URL would let anyone who can reach the API send
        # the key to their own server
        saved = self._user_config_store.get().llm
        if saved is None or saved.api_url != update.api_url:
            raise SettingsError("Enter the API key, which is required for a new URL")

    def update_github(self, update: GitHubConfigUpdate):
        """Keeps what the update leaves out, so the token and the signature setting,
        which share a card, don't clear each other."""
        saved = self._user_config_store.get().github
        token = update.api_token or (saved.api_token if saved else None)
        if token is None:
            raise SettingsError("Enter the API token")
        signature_ids = update.signature_ids
        if signature_ids is None and saved:
            signature_ids = saved.signature_ids
        self._user_config_store.save_github(
            GitHubConfig(api_token=token, signature_ids=signature_ids)
        )

    def update_sandbox(self, sandbox: SandboxConfig):
        self._user_config_store.save_sandbox(sandbox)

    def update_worker(self, max_concurrent_runs: int):
        try:
            worker = WorkerConfig(max_concurrent_runs=max_concurrent_runs)
        except ValidationError as e:
            raise SettingsError(
                "max_concurrent_runs must be a whole number from 1 to 10"
            ) from e
        self._user_config_store.save_worker(worker)

    def update_updater(self, enabled: bool):
        self._user_config_store.save_updater(UpdaterConfig(enabled=enabled))

    def check_updater(self) -> bool:
        return self._user_config_store.claim_updater_check(datetime.now(UTC))

    def update_quit_warning(self, quit_warning: QuitWarningConfig):
        self._user_config_store.save_quit_warning(quit_warning)

    def update_agent(self, agent: AgentConfig):
        self._user_config_store.save_agent(agent)

    def add_provider(self, provider: LLMProvider):
        if not providers.valid_name(provider.name):
            raise SettingsError(
                "The label can have letters, digits, '.', '_' and '-', up to 40"
            )
        if not providers.valid_type(provider.type):
            raise SettingsError(INVALID_TYPE)
        if not providers.valid_api_url(provider.api_url):
            raise SettingsError(INVALID_URL)
        if not provider.api_key.get_secret_value():
            raise SettingsError("Enter the API key")
        saved = self._user_config_store.get_providers()
        if providers.find_provider(saved, provider.name):
            raise SettingsError("A provider already has that label")
        self._user_config_store.save_providers([*saved, provider])

    def update_provider(self, name: str, update: LLMProviderUpdate):
        """Keeps the saved key when the update has none and the URL is the same. A new
        type keeps it too: the key still goes to the same server, in that type's
        header."""
        if update.type and not providers.valid_type(update.type):
            raise SettingsError(INVALID_TYPE)
        if not providers.valid_api_url(update.api_url):
            raise SettingsError(INVALID_URL)
        saved = self._user_config_store.get_providers()
        provider = providers.find_provider(saved, name)
        if provider is None:
            raise NotFoundError(NO_PROVIDER)
        if update.api_key is not None:
            provider.api_key = update.api_key
        elif provider.api_url != update.api_url:
            # Reusing the key for a new URL would let anyone who can reach the API send
            # the key to their own server
            raise SettingsError("Enter the API key, which is required for a new URL")
        provider.api_url = update.api_url
        provider.type = update.type or provider.type
        self._user_config_store.save_providers(saved)

    def delete_provider(self, name: str):
        saved = self._user_config_store.get_providers()
        kept = [p for p in saved if p.name.lower() != name.lower()]
        if len(kept) == len(saved):
            raise NotFoundError(NO_PROVIDER)
        self._user_config_store.save_providers(kept)
