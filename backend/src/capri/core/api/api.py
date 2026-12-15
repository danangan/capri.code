import logging
import sys
import threading
from collections.abc import Callable
from types import FrameType

import uvicorn
from fastapi import APIRouter, Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware

from ..agent_secret.service import AgentSecretService
from ..agent_secret.store import AgentSecretStore
from ..api_integration.service import ApiIntegrationService
from ..api_integration.store import ApiIntegrationStore
from ..chats.service import ChatService
from ..chats.store import ChatStore
from ..config import Config
from ..db.cache_store import CacheStore
from ..db.schema import needs_upgrade
from ..git.github import GitHubHelper
from ..llm import ContextWindowResolver, LLMClient, load_endpoint
from ..settings.service import SettingsService
from ..settings.store import open_cipher, open_user_config_store
from ..skills.service import SkillService
from ..skills.store import SkillStore
from ..tasks.run_store import RunStore
from ..tasks.service import TaskService
from ..tasks.task_store import TaskStore
from ..usage import UsageService, UsageStore
from .router import (
    create_api_integration_router,
    create_chat_router,
    create_config_router,
    create_health_router,
    create_model_router,
    create_repository_router,
    create_skill_router,
    create_task_router,
    create_usage_router,
)
from .router.common import ValidationFailed, validation
from .token import create_bearer_token_check, take_token

logger = logging.getLogger(__name__)

SHUTDOWN_TIMEOUT_SECONDS = 5


class _Server(uvicorn.Server):
    """Calls on_exit when it gets SIGTERM or SIGINT, before it starts to stop."""

    def __init__(self, config: uvicorn.Config, on_exit: Callable[[], None]):
        super().__init__(config)
        self._on_exit = on_exit

    def handle_exit(self, sig: int, frame: FrameType | None) -> None:
        if not self.should_exit:
            self._on_exit()
        super().handle_exit(sig, frame)


def _rescan_skills(skill_service: SkillService):
    try:
        skill_service.rescan()
    except Exception:
        logger.exception("Could not index the skill folders")


def _create_app(config: Config, api_token: str) -> tuple[FastAPI, ChatService]:
    database = config.database_path
    user_config_store = open_user_config_store(database)

    def get_endpoint():
        return load_endpoint(database)

    llm_client = LLMClient(
        get_endpoint,
        lambda: bool(user_config_store.get_providers()),
        lambda: user_config_store.get().agent.default_model,
    )
    api_integration_service = ApiIntegrationService(
        ApiIntegrationStore(database, open_cipher(database))
    )
    skill_store = SkillStore(database)

    github = GitHubHelper(
        user_config_store.get_github, config.gh_author_name, config.gh_author_email
    )
    context_windows = ContextWindowResolver(
        get_endpoint,
        lambda: user_config_store.get().agent.context_windows,
    )
    cache = CacheStore(database)
    task_service = TaskService(
        TaskStore(database),
        RunStore(database),
        context_window=context_windows.get,
        cache=cache,
    )
    chat_service = ChatService(
        ChatStore(database),
        user_config_store,
        github,
        api_integration_service,
        skill_store,
        context_windows.get,
        get_endpoint,
        config.debug,
        task_service=task_service,
        agent_secret_service=AgentSecretService(
            AgentSecretStore(database, open_cipher(database))
        ),
    )

    # Stops the chats' sandboxes
    app = FastAPI(on_shutdown=[chat_service.close])
    app.add_exception_handler(ValidationFailed, lambda _request, e: validation(str(e)))

    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=config.cors_origin_regex,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=config.allowed_hosts)

    app.include_router(create_health_router(get_endpoint))

    router = APIRouter(dependencies=[Depends(create_bearer_token_check(api_token))])

    router.include_router(create_chat_router(chat_service))

    router.include_router(create_config_router(SettingsService(user_config_store)))
    router.include_router(create_api_integration_router(api_integration_service))
    skill_service = SkillService(skill_store)
    # Skill files may have changed while the app was closed
    threading.Thread(target=_rescan_skills, args=(skill_service,), daemon=True).start()
    router.include_router(create_skill_router(skill_service))
    router.include_router(create_task_router(task_service))
    router.include_router(
        create_usage_router(UsageService(UsageStore(database), cache=cache))
    )
    router.include_router(create_model_router(llm_client, context_windows))
    router.include_router(create_repository_router(github))

    # Last, since it copies the router's routes
    app.include_router(router)

    return app, chat_service


def run():
    api_token = take_token()
    config = Config()
    logging.basicConfig(level=logging.DEBUG if config.debug else logging.INFO)
    if needs_upgrade(config.database_path):
        sys.exit("The database is from an older version. Run `main db migrate` first.")

    app, chat_service = _create_app(config, api_token)

    # Stops on SIGTERM, waiting this long for open requests, such as streams. Replies
    # in progress are saved as interrupted first, since they may not end in time.
    server_config = uvicorn.Config(
        app,
        host=config.host,
        port=config.port,
        timeout_graceful_shutdown=SHUTDOWN_TIMEOUT_SECONDS,
    )
    _Server(server_config, chat_service.interrupt).run()
