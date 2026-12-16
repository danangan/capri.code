import logging
import os
import signal
import sys
import threading
import time
from collections.abc import Callable
from types import FrameType

import uvicorn
from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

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
from .router.agent_secrets import create_agent_secret_router
from .router.common import ValidationFailed, validation
from .router.pinned import create_pinned_router
from .router.status import create_status_router
from .token import create_bearer_token_check, take_token

logger = logging.getLogger(__name__)

SHUTDOWN_TIMEOUT_SECONDS = 5
INTERNAL_ERROR = "Internal server error"
APP_PID_ENV = "CAPRI_APP_PID"
APP_CHECK_SECONDS = 2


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
    task_store, chat_store = TaskStore(database), ChatStore(database)
    agent_secret_service = AgentSecretService(
        AgentSecretStore(database, open_cipher(database))
    )
    task_service = TaskService(
        task_store,
        RunStore(database),
        context_window=context_windows.get,
        cache=cache,
    )
    chat_service = ChatService(
        chat_store,
        user_config_store,
        github,
        api_integration_service,
        skill_store,
        context_windows.get,
        get_endpoint,
        config.debug,
        task_service=task_service,
        agent_secret_service=agent_secret_service,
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

    allowed_hosts = {host.lower() for host in config.allowed_hosts}

    @app.middleware("http")
    async def check_host(request: Request, call_next):
        host = request.headers.get("host", "").rsplit(":", 1)[0].strip("[]")
        if host.lower() not in allowed_hosts:
            return JSONResponse({"detail": "Invalid host header"}, status_code=400)
        return await call_next(request)

    @app.exception_handler(Exception)
    async def internal_error(request: Request, e: Exception):
        # The error may name a path, a query or a driver's message
        logger.error(
            "The API could not serve %s %s",
            request.method,
            request.url.path,
            exc_info=e,
        )
        return JSONResponse({"detail": INTERNAL_ERROR}, status_code=500)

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
    router.include_router(create_agent_secret_router(agent_secret_service))
    router.include_router(create_pinned_router(chat_store, task_store))
    router.include_router(create_status_router(chat_service, task_service))

    # Last, since it copies the router's routes
    app.include_router(router)

    return app, chat_service


def watch_app(interval: float = APP_CHECK_SECONDS):
    """Stops the API when the app's process is gone. A reload in development, Ctrl-C or
    a crash kills the app without its shutdown, so the API stops itself instead of
    staying behind with the database open."""
    try:
        pid = int(os.environ.get(APP_PID_ENV, ""))
    except ValueError:
        return
    if pid <= 0:
        return
    while True:
        time.sleep(interval)
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            logger.info("The app exited, so the API stops (pid %d)", pid)
            os.kill(os.getpid(), signal.SIGTERM)
            return
        except PermissionError:
            pass


def run():
    api_token = take_token()
    config = Config()
    if needs_upgrade(config.database_path):
        sys.exit("The database is from an older version. Run `capri db migrate` first.")

    app, chat_service = _create_app(config, api_token)

    # Stops on SIGTERM, waiting this long for open requests, such as streams. Replies
    # in progress are saved as interrupted first, since they may not end in time.
    server_config = uvicorn.Config(
        app,
        host=config.host,
        port=config.port,
        timeout_graceful_shutdown=SHUTDOWN_TIMEOUT_SECONDS,
    )
    threading.Thread(target=watch_app, daemon=True).start()
    _Server(server_config, chat_service.interrupt).run()
