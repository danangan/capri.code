from datetime import datetime
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    Field,
    PositiveInt,
    SecretStr,
    StringConstraints,
)

ApiKey = Annotated[SecretStr, Field(min_length=1)]


def _strip_api_token(token: SecretStr) -> SecretStr:
    value = token.get_secret_value().strip()
    if not value:
        raise ValueError("must not be empty")
    return SecretStr(value)


ApiToken = Annotated[SecretStr, AfterValidator(_strip_api_token)]


ApiUrl = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^https?://\S+$")
]


class LLMConfig(BaseModel):
    """An OpenAI-compatible server."""

    api_url: ApiUrl
    api_key: ApiKey


class LLMConfigUpdate(BaseModel):
    api_url: ApiUrl
    api_key: ApiKey | None
    """None keeps the saved key, which is only allowed for the same URL."""


class LLMProvider(BaseModel):
    """An LLM server. Its name prefixes its models' ids."""

    name: str
    type: str
    """Which headers the gateway sends it, see providers.PROVIDER_TYPES."""
    api_url: str
    api_key: SecretStr


class LLMProviderUpdate(BaseModel):
    type: str = ""
    """Kept when empty."""
    api_url: str
    api_key: SecretStr | None = None
    """None keeps the saved key, which is only allowed for the same URL."""


class GitHubConfig(BaseModel):
    """A personal access token."""

    api_token: ApiToken
    signature_ids: bool | None = None
    """Puts the task, run or chat id lines in a pull request's signature. None until
    the user turns it off in Settings, which means on."""


class GitHubConfigUpdate(BaseModel):
    api_token: ApiToken | None = None
    """None keeps the saved token."""
    signature_ids: bool | None = None
    """None keeps the saved setting."""


class SandboxConfig(BaseModel):
    enabled: bool = Field(
        description="Runs tasks in a VM. Otherwise, they run directly on this computer."
    )


class AgentConfig(BaseModel):
    default_model: str | None = None
    """Preselected for new chats and tasks while the LLM server lists it."""
    context_windows: dict[str, PositiveInt] = {}
    """By model ID. Takes the place of what the LLM server reports."""


MIN_CONCURRENT_RUNS = 1
MAX_CONCURRENT_RUNS = 10


class WorkerConfig(BaseModel):
    max_concurrent_runs: int = Field(
        default=MIN_CONCURRENT_RUNS, ge=MIN_CONCURRENT_RUNS, le=MAX_CONCURRENT_RUNS
    )
    """How many task runs happen at once. Runs beyond it wait for one to end."""


class UpdaterConfig(BaseModel):
    enabled: bool = True
    last_checked_at: datetime | None = None


class QuitWarningConfig(BaseModel):
    disabled: bool = False


class UserConfig(BaseModel):
    llm: LLMConfig | None = None
    providers: list[LLMProvider] = []
    github: GitHubConfig | None = None
    sandbox: SandboxConfig = SandboxConfig(enabled=True)
    agent: AgentConfig = AgentConfig()
    worker: WorkerConfig = WorkerConfig()
    updater: UpdaterConfig = UpdaterConfig()
    quit_warning: QuitWarningConfig = QuitWarningConfig()
