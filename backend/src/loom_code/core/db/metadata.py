"""Every table, which Alembic compares with the database."""

from ..chats.db_models import Chat, ChatMessage
from ..integrations.db_models import InstanceRow
from ..settings.db_models import UserConfigRow
from ..skills.db_models import SkillRow
from ..tasks.db_models import Log, Run, Task
from ..variables.db_models import VariableRow
from .orm import Base
from .system_data import SystemData

metadata = Base.metadata

__all__ = [
    "Chat",
    "ChatMessage",
    "InstanceRow",
    "Log",
    "Run",
    "SkillRow",
    "SystemData",
    "Task",
    "UserConfigRow",
    "VariableRow",
    "metadata",
]
