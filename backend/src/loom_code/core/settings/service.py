from .dto import (
    AgentConfig,
    GitHubConfig,
    GitHubConfigUpdate,
    LLMConfig,
    LLMConfigUpdate,
    SandboxConfig,
    UserConfig,
)
from .store import UserConfigStore


class SettingsError(Exception):
    """The change is incomplete. The message says what's missing."""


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
        token = update.api_token
        if token is None and (saved := self._user_config_store.get().github):
            token = saved.api_token
        if token is None:
            raise SettingsError("Enter the API token")
        self._user_config_store.save_github(GitHubConfig(api_token=token))

    def update_sandbox(self, sandbox: SandboxConfig):
        self._user_config_store.save_sandbox(sandbox)

    def update_agent(self, agent: AgentConfig):
        self._user_config_store.save_agent(agent)
