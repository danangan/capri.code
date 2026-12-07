from fastapi import APIRouter, Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware

from ..chats.api import create_chat_router
from ..chats.service import ChatService
from ..chats.store import ChatStore
from ..config import Config
from ..git.api import create_repository_router
from ..git.github import GitHubHelper
from ..integrations.api import create_integration_router
from ..integrations.manager import IntegrationManager
from ..integrations.registry import INTEGRATIONS
from ..integrations.store import InstanceStore
from ..llm import LLMClient, LLMUnavailableError
from ..settings.api import create_config_router, create_model_router
from ..settings.store import open_cipher, open_user_config_store
from ..skills.api import create_skill_router
from ..skills.extractor import SkillExtractor
from ..skills.store import SkillStore
from ..tasks.api import create_task_router
from ..tasks.run_store import RunStore
from ..tasks.store import TaskStore
from ..variables.api import create_variable_router
from ..variables.store import VariableStore
from .health import create_health_router
from .token import create_bearer_token_check


def create_app(config: Config, api_token: str) -> FastAPI:
    database = config.database_path
    user_config_store = open_user_config_store(database)
    variable_store = VariableStore(database, open_cipher(database))
    llm_client = LLMClient(user_config_store.get_llm)
    integration_manager = IntegrationManager(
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
        integration_manager,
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

    router.include_router(create_config_router(user_config_store))
    router.include_router(create_variable_router(variable_store))
    router.include_router(create_integration_router(integration_manager))
    skill_extractor = SkillExtractor(
        user_config_store.get_llm,
        llm_client.get_default_model,
        config.llm_context_window,
    )
    router.include_router(create_skill_router(skill_store, skill_extractor))
    router.include_router(
        create_task_router(TaskStore(database), RunStore(database), model_for_task)
    )
    router.include_router(create_model_router(llm_client))
    router.include_router(create_repository_router(github))

    # Last, since it copies the router's routes
    app.include_router(router)

    return app
