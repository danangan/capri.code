from typing import Protocol

from fastapi import APIRouter, HTTPException, status

from ..llm import LLMNotConfiguredError, LLMUnavailableError, pick_default_model
from .models import (
    GitHubConfig,
    GitHubConfigUpdate,
    LLMConfig,
    LLMConfigUpdate,
    ModelList,
    SandboxConfig,
    UserConfig,
    UserConfigPublic,
)


class LLMClientProtocol(Protocol):
    def list_models(self) -> list[str]: ...

    def get_default_model(self) -> str: ...


class UserConfigStoreProtocol(Protocol):
    def get(self) -> UserConfig: ...

    def save_llm(self, llm: LLMConfig) -> None: ...

    def save_github(self, github: GitHubConfig) -> None: ...

    def save_sandbox(self, sandbox: SandboxConfig) -> None: ...


def create_config_router(user_config_store: UserConfigStoreProtocol) -> APIRouter:
    router = APIRouter(prefix="/config")

    @router.get("", response_model=UserConfigPublic)
    def get_config() -> UserConfig:
        return user_config_store.get()

    @router.put("/llm", status_code=status.HTTP_204_NO_CONTENT)
    def update_llm_config(update: LLMConfigUpdate):
        if update.api_key is not None:
            user_config_store.save_llm(
                LLMConfig(api_url=update.api_url, api_key=update.api_key)
            )
            return
        # Reusing the key for a new URL would let anyone who can reach this API send
        # the key to their own server
        saved = user_config_store.get().llm
        if saved is None or saved.api_url != update.api_url:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Enter the API key, which is required for a new URL",
            )

    @router.put("/github", status_code=status.HTTP_204_NO_CONTENT)
    def update_github_config(update: GitHubConfigUpdate):
        saved = user_config_store.get().github
        if update.auth_type == "token":
            token = update.api_token
            if token is None and saved is not None and saved.auth_type == "token":
                token = saved.api_token
            if token is None:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT, "Enter the API token"
                )
            user_config_store.save_github(
                GitHubConfig(auth_type="token", api_token=token)
            )
            return

        private_key = update.app_private_key
        if private_key is None and saved is not None and saved.auth_type == "app":
            private_key = saved.app_private_key
        if private_key is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Enter the private key"
            )
        client_id = update.app_client_id
        if client_id is None and saved is not None and saved.auth_type == "app":
            client_id = saved.app_client_id
        if client_id is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Enter the Client ID"
            )
        user_config_store.save_github(
            GitHubConfig(
                auth_type="app",
                app_client_id=client_id,
                app_private_key=private_key,
            )
        )

    @router.put("/sandbox", status_code=status.HTTP_204_NO_CONTENT)
    def update_sandbox_config(update: SandboxConfig):
        user_config_store.save_sandbox(update)

    return router


def create_model_router(llm_client: LLMClientProtocol) -> APIRouter:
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
        return ModelList(default=pick_default_model(models), models=models)

    return router
