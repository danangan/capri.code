import logging
import sys

import uvicorn
from fastapi import APIRouter, Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware

from ..chats.service import ChatService
from ..chats.store import ChatStore
from ..config import Config
from ..git.github import GitHubHelper
from ..integrations.registry import INTEGRATIONS
from ..integrations.service import IntegrationService
from ..integrations.store import InstanceStore
from ..llm import LLMClient, LLMUnavailableError
from ..settings.service import SettingsService
from ..settings.store import open_cipher, open_user_config_store
from ..skills.extractor import SkillExtractor
from ..skills.service import SkillService
from ..skills.store import SkillStore
from ..tasks.run_store import RunStore
from ..tasks.service import TaskService
from ..tasks.task_store import TaskStore
from ..variables.service import VariableService
from ..variables.store import VariableStore
from .router import (
    create_chat_router,
    create_config_router,
    create_health_router,
    create_integration_router,
    create_model_router,
    create_repository_router,
    create_skill_router,
    create_task_router,
    create_variable_router,
)
from .token import create_bearer_token_check, take_token

SHUTDOWN_TIMEOUT_SECONDS = 5
from ..db.schema import needs_upgrade


def _create_app(config: Config, api_token: str) -> FastAPI:
    database = config.database_path
    user_config_store = open_user_config_store(database)
    variable_store = VariableStore(database, open_cipher(database))
    llm_client = LLMClient(user_config_store.get_llm)
    integration_service = IntegrationService(
        INTEGRATIONS, InstanceStore(database), variable_store
    )
    skill_store = SkillStore(database)

    def model_for_task() -> str | None:
        # None: the agent picks the LLM server's default when the task runs
        try:
            return llm_client.get_default_model()
        except LLMUnavailableError:
            return None

    github = GitHubHelper(
        user_config_store.get_github, config.gh_author_name, config.gh_author_email
    )
    chat_service = ChatService(
        ChatStore(database),
        user_config_store,
        github,
        integration_service,
        skill_store,
        config.llm_context_window,
        config.debug,
    )

    # Stops the chats' sandboxes
    app = FastAPI(on_shutdown=[chat_service.close])

    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=config.cors_origin_regex,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=config.allowed_hosts)

    app.include_router(create_health_router())

    router = APIRouter(dependencies=[Depends(create_bearer_token_check(api_token))])

    router.include_router(create_chat_router(chat_service))

    router.include_router(create_config_router(SettingsService(user_config_store)))
    router.include_router(create_variable_router(VariableService(variable_store)))
    router.include_router(create_integration_router(integration_service))
    skill_extractor = SkillExtractor(
        user_config_store.get_llm,
        llm_client.get_default_model,
        config.llm_context_window,
    )
    router.include_router(
        create_skill_router(SkillService(skill_store, skill_extractor))
    )
    task_service = TaskService(TaskStore(database), RunStore(database), model_for_task)
    router.include_router(create_task_router(task_service))
    router.include_router(create_model_router(llm_client))
    router.include_router(create_repository_router(github))

    # Last, since it copies the router's routes
    app.include_router(router)

    return app


def run():
    api_token = take_token()
    config = Config()
    logging.basicConfig(level=logging.DEBUG if config.debug else logging.INFO)
    if needs_upgrade(config.database_path):
        sys.exit("The database is from an older version. Run `main db migrate` first.")

    app = _create_app(config, api_token)

    # Stops on SIGTERM, waiting this long for open requests, such as streams
    uvicorn.run(
        app,
        host=config.host,
        port=config.port,
        timeout_graceful_shutdown=SHUTDOWN_TIMEOUT_SECONDS,
    )
