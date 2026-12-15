from datetime import datetime

from fastapi import APIRouter, HTTPException, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, SecretStr

from ...llm import (
    DEFAULT_CONTEXT_WINDOW,
    ContextWindowResolver,
    LLMClient,
    LLMNotConfiguredError,
    LLMUnavailableError,
    pick_default_model,
)
from ...settings import dto, providers
from ...settings.service import NotFoundError, SettingsError, SettingsService


def _validation(message: str) -> JSONResponse:
    """FastAPI's validation error shape, which the UI joins."""
    return JSONResponse(
        {"detail": [{"msg": message}]},
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
    )


def _unprocessable(e: SettingsError) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e))


class ProviderPublic(BaseModel):
    """Never has the key."""

    name: str
    type: str
    api_url: str


class GitHubConfigPublic(BaseModel):
    """There once a token is saved. The token itself is never returned."""

    signature_ids: bool


class SandboxConfig(BaseModel):
    enabled: bool = False


class AgentConfig(BaseModel):
    default_model: str | None = None
    context_windows: dict[str, int] = {}


class WorkerConfig(BaseModel):
    max_concurrent_runs: int = 0


class UpdaterConfig(BaseModel):
    enabled: bool = False
    last_checked_at: datetime | None = None


class QuitWarningConfig(BaseModel):
    disabled: bool = False


class UserConfigPublic(BaseModel):
    providers: list[ProviderPublic]
    github: GitHubConfigPublic | None
    sandbox: SandboxConfig
    agent: AgentConfig
    worker: WorkerConfig
    updater: UpdaterConfig
    quit_warning: QuitWarningConfig


class GitHubConfigUpdate(BaseModel):
    api_token: str | None = None
    signature_ids: bool | None = None


class UpdaterConfigUpdate(BaseModel):
    enabled: bool = False


class ProviderCreate(BaseModel):
    name: str = ""
    type: str = ""
    api_url: str = ""
    api_key: str = ""


class ProviderUpdate(BaseModel):
    type: str = ""
    api_url: str = ""
    api_key: str | None = None


class ModelList(BaseModel):
    """`default` is None when no provider can be used, and `problem` says why."""

    default: str | None = None
    models: list[str]
    provider_errors: dict[str, str]
    """Why a provider's models are missing, by its name."""
    error: str | None = None
    problem: str | None = None


class ContextWindows(BaseModel):
    """What the providers report, in tokens. `default` is used for a model with neither
    a setting nor a reported window."""

    detected: dict[str, int]
    default: int


def _public(config: dto.UserConfig) -> UserConfigPublic:
    github = None
    if config.github is not None:
        github = GitHubConfigPublic(
            signature_ids=config.github.signature_ids is not False
        )
    return UserConfigPublic(
        providers=[
            ProviderPublic(name=p.name, type=p.type, api_url=p.api_url)
            for p in config.providers
        ],
        github=github,
        sandbox=SandboxConfig(enabled=config.sandbox.enabled),
        agent=AgentConfig(
            default_model=config.agent.default_model,
            context_windows=config.agent.context_windows,
        ),
        worker=WorkerConfig(max_concurrent_runs=config.worker.max_concurrent_runs),
        updater=UpdaterConfig(
            enabled=config.updater.enabled,
            last_checked_at=config.updater.last_checked_at,
        ),
        quit_warning=QuitWarningConfig(disabled=config.quit_warning.disabled),
    )


def _add_provider_routes(router: APIRouter, service: SettingsService):
    """A provider's key is only written, never returned."""

    @router.post("/providers", status_code=status.HTTP_201_CREATED)
    def add_provider(body: ProviderCreate):
        provider = dto.LLMProvider(
            name=body.name.strip(),
            type=body.type.strip() or providers.OPENAI,
            api_url=body.api_url.strip(),
            api_key=SecretStr(body.api_key.strip()),
        )
        try:
            service.add_provider(provider)
        except SettingsError as e:
            raise _unprocessable(e) from None

    @router.put("/providers/{name}", status_code=status.HTTP_204_NO_CONTENT)
    def update_provider(name: str, body: ProviderUpdate):
        key = None
        if body.api_key is not None:
            if not (stripped := body.api_key.strip()):
                return _validation("api_key must not be empty")
            key = SecretStr(stripped)
        update = dto.LLMProviderUpdate(
            type=body.type.strip(), api_url=body.api_url.strip(), api_key=key
        )
        try:
            service.update_provider(name, update)
        except SettingsError as e:
            raise _unprocessable(e) from None
        except NotFoundError as e:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from None
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.delete("/providers/{name}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_provider(name: str):
        try:
            service.delete_provider(name)
        except NotFoundError as e:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from None


def create_config_router(service: SettingsService) -> APIRouter:
    router = APIRouter(prefix="/config")
    _add_provider_routes(router, service)
    no_content = status.HTTP_204_NO_CONTENT

    @router.get("", response_model=UserConfigPublic)
    def get_config():
        return _public(service.get_config())

    @router.put("/github", status_code=no_content)
    def update_github_config(body: GitHubConfigUpdate):
        token = None
        if body.api_token is not None:
            if not (stripped := body.api_token.strip()):
                return _validation("api_token must not be empty")
            token = SecretStr(stripped)
        update = dto.GitHubConfigUpdate(
            api_token=token, signature_ids=body.signature_ids
        )
        try:
            service.update_github(update)
        except SettingsError as e:
            raise _unprocessable(e) from None
        return Response(status_code=no_content)

    @router.put("/sandbox", status_code=no_content)
    def update_sandbox_config(body: SandboxConfig):
        service.update_sandbox(dto.SandboxConfig(enabled=body.enabled))

    @router.put("/worker", status_code=no_content)
    def update_worker_config(body: WorkerConfig):
        try:
            service.update_worker(body.max_concurrent_runs)
        except SettingsError as e:
            return _validation(str(e))
        return Response(status_code=no_content)

    @router.put("/updater", status_code=no_content)
    def update_updater_config(body: UpdaterConfigUpdate):
        service.update_updater(body.enabled)

    @router.put("/quit-warning", status_code=no_content)
    def update_quit_warning_config(body: QuitWarningConfig):
        service.update_quit_warning(dto.QuitWarningConfig(disabled=body.disabled))

    @router.post("/updater/check")
    def check_updater() -> dict[str, bool]:
        return {"check": service.check_updater()}

    @router.put("/agent", status_code=no_content)
    def update_agent_config(body: AgentConfig):
        model = body.default_model
        if model is not None and not (model := model.strip()):
            return _validation("default_model must not be empty")
        windows = {}
        for name, window in body.context_windows.items():
            if not (name := name.strip()) or window <= 0:
                return _validation(
                    "context_windows needs a model and a positive number of tokens"
                )
            windows[name] = window
        service.update_agent(
            dto.AgentConfig(default_model=model, context_windows=windows)
        )
        return Response(status_code=no_content)

    return router


def create_model_router(
    llm_client: LLMClient, context_windows: ContextWindowResolver
) -> APIRouter:
    """Lists every provider's models and their context windows."""
    router = APIRouter(prefix="/models")

    @router.get("")
    def list_models() -> ModelList:
        # Also the health check: it reaches every provider through the gateway. It's
        # unreachable only if no provider answered.
        try:
            listed = llm_client.list_models()
        except LLMUnavailableError as e:
            problem = (
                "not_configured"
                if isinstance(e, LLMNotConfiguredError)
                else "unreachable"
            )
            return ModelList(
                models=[],
                provider_errors={},
                error=f"Could not list models: {e}",
                problem=problem,
            )
        errors = {error.provider: error.message for error in listed.errors}
        models = listed.ids()
        if not models and errors:
            return ModelList(
                models=[],
                provider_errors=errors,
                error="Could not list models: no LLM provider could be reached",
                problem="unreachable",
            )
        return ModelList(
            default=pick_default_model(models, llm_client.get_preferred_model()),
            models=models,
            provider_errors=errors,
        )

    @router.get("/context-windows")
    def get_context_windows() -> ContextWindows:
        return ContextWindows(
            detected=context_windows.detected(), default=DEFAULT_CONTEXT_WINDOW
        )

    return router
