from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field, PositiveInt, StringConstraints

from ...context_window import DEFAULT_CONTEXT_WINDOW, ContextWindowResolver
from ...llm import (
    LLMClient,
    LLMNotConfiguredError,
    LLMUnavailableError,
    pick_default_model,
)
from ...settings import dto
from ...settings.dto import ApiKey, ApiToken, ApiUrl
from ...settings.service import SettingsError, SettingsService


class ModelList(BaseModel):
    """`default` is None when the LLM server can't be used, and `problem` says why."""

    default: str | None
    models: list[str]
    error: str | None = None
    problem: Literal["not_configured", "unreachable"] | None = None


class LLMConfigPublic(BaseModel):
    """An OpenAI-compatible server. Its key is never returned."""

    api_url: str


class GitHubConfigPublic(BaseModel):
    """A personal access token, which is never returned."""


class SandboxConfig(BaseModel):
    enabled: bool = Field(
        description="Runs tasks in a VM. Otherwise, they run directly on this computer."
    )

    def to_dto(self) -> dto.SandboxConfig:
        return dto.SandboxConfig(enabled=self.enabled)


ModelId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class AgentConfig(BaseModel):
    default_model: str | None = Field(
        default=None,
        min_length=1,
        description="Preselected for new chats and tasks while the LLM server lists it",
    )
    context_windows: dict[ModelId, PositiveInt] = Field(
        default_factory=dict,
        description="Tokens, by model ID. Takes the place of what the LLM server reports.",
    )

    def to_dto(self) -> dto.AgentConfig:
        return dto.AgentConfig(
            default_model=self.default_model, context_windows=self.context_windows
        )


class ContextWindows(BaseModel):
    """What the LLM server reports, in tokens. The key "*" applies to every model.
    `default` is used for a model with neither a setting nor a reported window."""

    detected: dict[str, int]
    default: int


class UserConfigPublic(BaseModel):
    llm: LLMConfigPublic | None
    github: GitHubConfigPublic | None
    sandbox: SandboxConfig
    agent: AgentConfig


class LLMConfigUpdate(BaseModel):
    api_url: ApiUrl
    api_key: ApiKey | None = Field(
        default=None, description="Required when the URL changes"
    )

    def to_dto(self) -> dto.LLMConfigUpdate:
        return dto.LLMConfigUpdate(api_url=self.api_url, api_key=self.api_key)


class GitHubConfigUpdate(BaseModel):
    api_token: ApiToken | None = Field(
        default=None, description="Keeps the saved token if omitted"
    )

    def to_dto(self) -> dto.GitHubConfigUpdate:
        return dto.GitHubConfigUpdate(api_token=self.api_token)


def _incomplete(e: SettingsError) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e))


def create_config_router(settings_service: SettingsService) -> APIRouter:
    router = APIRouter(prefix="/config")

    @router.get("", response_model=UserConfigPublic)
    def get_config():
        return settings_service.get_config()

    @router.put("/llm", status_code=status.HTTP_204_NO_CONTENT)
    def update_llm_config(update: LLMConfigUpdate):
        try:
            settings_service.update_llm(update.to_dto())
        except SettingsError as e:
            raise _incomplete(e) from None

    @router.put("/github", status_code=status.HTTP_204_NO_CONTENT)
    def update_github_config(update: GitHubConfigUpdate):
        try:
            settings_service.update_github(update.to_dto())
        except SettingsError as e:
            raise _incomplete(e) from None

    @router.put("/sandbox", status_code=status.HTTP_204_NO_CONTENT)
    def update_sandbox_config(update: SandboxConfig):
        settings_service.update_sandbox(update.to_dto())

    @router.put("/agent", status_code=status.HTTP_204_NO_CONTENT)
    def update_agent_config(update: AgentConfig):
        settings_service.update_agent(update.to_dto())

    return router


def create_model_router(
    llm_client: LLMClient, context_windows: ContextWindowResolver
) -> APIRouter:
    router = APIRouter(prefix="/models")

    @router.get("")
    def list_models() -> ModelList:
        # Also the health check: it reaches the LLM server with the saved key
        try:
            models = llm_client.list_models()
        except LLMUnavailableError as e:
            problem = (
                "not_configured"
                if isinstance(e, LLMNotConfiguredError)
                else "unreachable"
            )
            return ModelList(
                default=None,
                models=[],
                error=f"Could not list models: {e}",
                problem=problem,
            )
        return ModelList(
            default=pick_default_model(models, llm_client.get_preferred_model()),
            models=models,
        )

    @router.get("/context-windows")
    def get_context_windows() -> ContextWindows:
        return ContextWindows(
            detected=context_windows.detected(), default=DEFAULT_CONTEXT_WINDOW
        )

    return router
