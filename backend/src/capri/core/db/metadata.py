"""Every table, which Alembic compares with the database."""

from ..api_integration.db_models import ApiIntegrationRow
from ..chats.db_models import Chat, ChatMessage
from ..settings.db_models import UserConfigRow
from ..skills.db_models import SkillRow
from ..tasks.db_models import Log, Run, Task
from .orm import Base
from .system_data import SystemData

metadata = Base.metadata

__all__ = [
    "ApiIntegrationRow",
    "Chat",
    "ChatMessage",
    "Log",
    "Run",
    "SkillRow",
    "SystemData",
    "Task",
    "UserConfigRow",
    "metadata",
]
