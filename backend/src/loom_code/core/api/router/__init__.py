from .chats import create_chat_router
from .git import create_repository_router
from .health import create_health_router
from .integrations import create_integration_router
from .settings import create_config_router, create_model_router
from .skills import create_skill_router
from .tasks import create_task_router
from .variables import create_variable_router

__all__ = [
    "create_chat_router",
    "create_config_router",
    "create_health_router",
    "create_integration_router",
    "create_model_router",
    "create_repository_router",
    "create_skill_router",
    "create_task_router",
    "create_variable_router",
]
