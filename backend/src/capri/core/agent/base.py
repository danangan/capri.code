"""What chats and tasks share: the system prompt's base, and the agent loop with its
tools."""

from collections.abc import Sequence
from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    SummarizationMiddleware,
    TodoListMiddleware,
)
from langchain.chat_models import BaseChatModel

from ..api_integration.dto import ApiIntegration
from ..skills.dto import Skill
from .context import AgentContext
from .middleware import IntegrationErrorMiddleware, create_context_middleware
from .prompts import BASE_PROMPT, INTEGRATION_PROMPT, SKILL_PROMPT
from .tools import api_integration
from .tools.tools import create_tools


def _join_prompts(
    mode: Sequence[str],
    sandbox: str,
    api_integrations: Sequence[ApiIntegration],
    skills: Sequence[Skill],
    end: Sequence[str] = (),
) -> str:
    """BASE_PROMPT comes first and states its own precedence, so later parts, such as the
    user's own instructions, can't remove it."""
    parts = [BASE_PROMPT, *mode, sandbox]
    if api_integrations:
        parts.append(INTEGRATION_PROMPT)
    if skills:
        lines = [f"- {skill.name}: {skill.description}" for skill in skills]
        parts.append(SKILL_PROMPT.format(skills="\n".join(lines)))
    parts.extend(end)
    return "\n\n".join(part.strip() for part in parts if part.strip())


def build_agent(
    model: BaseChatModel,
    system_prompt: str,
    api_integrations: Sequence[ApiIntegration],
    skills: Sequence[Skill],
    context_window: int,
    summarization: type[SummarizationMiddleware],
):
    middleware: list[AgentMiddleware[Any, Any]] = [
        TodoListMiddleware(),
        *create_context_middleware(model, context_window, summarization),
        # Last, so the others also apply to the errors
        IntegrationErrorMiddleware(api_integration.TOOL_NAMES),
    ]
    return create_agent(
        model=model,
        tools=create_tools(model, context_window, api_integrations, skills),
        system_prompt=system_prompt,
        middleware=middleware,
        context_schema=AgentContext,
    )
