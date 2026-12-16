from collections.abc import Sequence

from langchain.chat_models import BaseChatModel

from ...agent_secret.dto import SecretMeta
from ...api_integration.dto import ApiIntegration
from ...skills.dto import Skill
from ...skills.tool import SkillTools
from ...tasks.run_context import RunContextTools
from ...tasks.task_discovery import TaskDiscoveryTools
from ...tasks.task_tools import TaskTools
from ..binding import ToolBinding
from .api_integration import create_api_tools
from .browser import create_web_browser
from .calculator import calculator
from .gh import run_gh_command
from .git import call_github_api, run_github_command
from .sandbox import run_command
from .secret import create_secret_tools
from .skills import skill_tool_bindings
from .tasks import (
    run_context_tool_bindings,
    task_discovery_tool_bindings,
    task_tool_bindings,
)
from .todos import write_todos

RUN_CONTEXT_TOOL = "get_current_run"
TASK_TOOL = "create_task"
TASK_DISCOVERY_TOOL = "list_tasks"


def create_tools(
    model: BaseChatModel,
    context_window: int,
    integrations: Sequence[ApiIntegration] = (),
    skills: Sequence[Skill] = (),
    secret_metas: Sequence[SecretMeta] = (),
) -> list[ToolBinding]:
    """Every tool the agent has. The API integrations', skills' and secrets' only if
    there are some. The skill tools search the saved skills, so the system prompt only
    has to say that they exist."""
    tools = [
        write_todos(),
        run_github_command(),
        call_github_api(),
        run_gh_command(),
        run_command(),
        calculator(),
        create_web_browser(model, context_window // 2),
        *create_api_tools(integrations),
    ]
    if skills:
        tools += skill_tool_bindings(SkillTools(skills, context_window // 4))
    return tools + create_secret_tools(secret_metas)


def create_chat_tools(
    model: BaseChatModel,
    context_window: int,
    integrations: Sequence[ApiIntegration] = (),
    skills: Sequence[Skill] = (),
    secret_metas: Sequence[SecretMeta] = (),
    task_tools: TaskTools | None = None,
    discovery: TaskDiscoveryTools | None = None,
) -> list[ToolBinding]:
    """With the tools to set up tasks from what the user describes, and read them."""
    tools = create_tools(model, context_window, integrations, skills, secret_metas)
    if task_tools is not None:
        tools += task_tool_bindings(task_tools)
    if discovery is not None:
        tools += task_discovery_tool_bindings(discovery)
    return tools


def create_task_tools(
    model: BaseChatModel,
    context_window: int,
    integrations: Sequence[ApiIntegration] = (),
    skills: Sequence[Skill] = (),
    secret_metas: Sequence[SecretMeta] = (),
    run_tools: RunContextTools | None = None,
    discovery: TaskDiscoveryTools | None = None,
) -> list[ToolBinding]:
    """With the tools about the run and other tasks, which a chat has no run for."""
    tools = create_tools(model, context_window, integrations, skills, secret_metas)
    if run_tools is not None:
        tools += run_context_tool_bindings(run_tools)
    if discovery is not None:
        tools += task_discovery_tool_bindings(discovery)
    return tools


def has_tool(tools: Sequence[ToolBinding], name: str) -> bool:
    return any(tool.name == name for tool in tools)
