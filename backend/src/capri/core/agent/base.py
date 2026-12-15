"""The agent loop, which chats and tasks share."""

from collections.abc import Callable, Sequence
from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware
from langchain.chat_models import BaseChatModel

from .binding import ToolBinding
from .context import AgentContext
from .middleware import Confirm, ToolRunMiddleware
from .summarize import SummarizationMiddleware


def build_agent(
    model: BaseChatModel,
    system_prompt: str,
    tools: Sequence[ToolBinding],
    context_window: int,
    keep_first: bool = False,
    confirm: Callable[[], Confirm | None] = lambda: None,
):
    """There's no step limit: a task stops at its timeout, a chat when the user stops
    it."""
    middleware: list[AgentMiddleware[Any, Any]] = [
        SummarizationMiddleware(model, context_window, system_prompt, keep_first),
        ToolRunMiddleware(context_window, confirm),
    ]
    return create_agent(
        model=model,
        tools=list(tools),
        system_prompt=system_prompt,
        middleware=middleware,
        context_schema=AgentContext,
    )
