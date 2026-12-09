from collections.abc import Sequence

from langchain.chat_models import BaseChatModel
from langchain.tools import BaseTool

from ...api_integration.dto import ApiIntegration
from ...skills.dto import Skill
from ...skills.tool import create_skill_tool
from .api_integration import create_api_tools
from .browser import create_web_browser
from .calculator import calculator
from .git import call_github_api, run_github_command
from .sandbox import run_command


def create_tools(
    model: BaseChatModel,
    context_window: int,
    api_integrations: Sequence[ApiIntegration] = (),
    skills: Sequence[Skill] = (),
) -> list[BaseTool]:
    """Every tool the agent has. The API integrations' and skills' only if there are some."""
    return [
        run_github_command,
        call_github_api,
        run_command,
        calculator,
        # A quarter of the window at 2 chars/token, like ToolOutputLimitMiddleware
        create_web_browser(model, max_chars=context_window // 2),
        *create_api_tools(list(api_integrations)),
        # Half of what one tool can return, see ToolOutputLimitMiddleware
        *([create_skill_tool(skills, context_window // 4)] if skills else []),
    ]
