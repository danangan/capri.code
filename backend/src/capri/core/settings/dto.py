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


class GitHubConfig(BaseModel):
    """A personal access token."""

    api_token: ApiToken


class GitHubConfigUpdate(BaseModel):
    api_token: ApiToken | None
    """None keeps the saved token."""


class SandboxConfig(BaseModel):
    enabled: bool = Field(
        description="Runs tasks in a VM. Otherwise, they run directly on this computer."
    )


class AgentConfig(BaseModel):
    default_model: str | None = None
    """Preselected for new chats and tasks while the LLM server lists it."""
    context_windows: dict[str, PositiveInt] = {}
    """By model ID. Takes the place of what the LLM server reports."""


class UserConfig(BaseModel):
    llm: LLMConfig | None = None
    github: GitHubConfig | None = None
    sandbox: SandboxConfig = SandboxConfig(enabled=True)
    agent: AgentConfig = AgentConfig()
