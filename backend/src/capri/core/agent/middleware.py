import json
import logging
from collections.abc import Callable, Collection
from typing import Any

from langchain.agents.middleware import AgentMiddleware, SummarizationMiddleware
from langchain.chat_models import BaseChatModel
from langchain.messages import AIMessage, ToolMessage
from langgraph.prebuilt.tool_node import ToolCallRequest
from langgraph.types import Command

from ..security.redaction import PLACEHOLDER, redact
from .tools.api_integration import IntegrationError

logger = logging.getLogger(__name__)


def _truncate(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    head = max_chars // 2
    tail = max_chars - head
    return (
        f"{text[:head]}\n\n"
        f"[{len(text) - max_chars} characters omitted. Narrow the command or request "
        "to see them, e.g. with grep, head, sed -n, or pagination.]\n\n"
        f"{text[len(text) - tail :]}"
    )


def _content_text(message: ToolMessage) -> str:
    # GitHub responses such as directory listings can pass for content blocks.
    if isinstance(message.content, str):
        return message.content
    return json.dumps(message.content, ensure_ascii=False)


class SecretRedactionMiddleware(AgentMiddleware[Any, Any]):
    """Removes secrets from tool results before they reach the agent's state.

    LangChain's PIIMiddleware does it before the next model call, after the results
    have already been logged.
    """

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[Any]],
    ) -> ToolMessage | Command[Any]:
        # Otherwise, the agent could replace a real secret with the placeholder
        if PLACEHOLDER in json.dumps(request.tool_call["args"], default=str):
            return ToolMessage(
                f"Not run: {PLACEHOLDER} stands for a hidden value, so it can't be used "
                "in a tool call. Keep the real value by only editing the text around "
                "it, or ask the user for help.",
                name=request.tool_call["name"],
                tool_call_id=request.tool_call["id"],
                status="error",
            )

        result = handler(request)
        if not isinstance(result, ToolMessage):
            return result
        content = _content_text(result)
        redacted = redact(content)
        if redacted == content:
            return result
        return result.model_copy(update={"content": redacted})


class ToolOutputLimitMiddleware(AgentMiddleware[Any, Any]):
    """Caps the combined output of the tool calls made in one model turn."""

    def __init__(self, max_chars: int):
        super().__init__()
        self._max_chars = max_chars

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[Any]],
    ) -> ToolMessage | Command[Any]:
        result = handler(request)
        if not isinstance(result, ToolMessage):
            return result

        last_message = request.state["messages"][-1]
        calls = (
            len(last_message.tool_calls) if isinstance(last_message, AIMessage) else 1
        )
        max_chars = self._max_chars // max(calls, 1)

        content = _content_text(result)
        if len(content) <= max_chars:
            return result
        return result.model_copy(update={"content": _truncate(content, max_chars)})


class IntegrationErrorMiddleware(AgentMiddleware[Any, Any]):
    """Returns errors from integrations' tools to the agent. Otherwise, they'd end the task."""

    def __init__(self, tool_names: Collection[str]):
        super().__init__()
        self._tool_names = tool_names

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[Any]],
    ) -> ToolMessage | Command[Any]:
        name = request.tool_call["name"]
        if name not in self._tool_names:
            return handler(request)
        try:
            return handler(request)
        except IntegrationError as e:
            error = str(e)
        except Exception as e:  # noqa: BLE001
            # Not logger.exception, since its message could have secrets
            logger.error("Integration tool %s failed (%s)", name, type(e).__name__)
            error = (
                f"The tool failed unexpectedly ({type(e).__name__}). If it was making"
                " a change, check whether it did before trying again"
            )
        return ToolMessage(
            f"Error: {error}",
            name=name,
            tool_call_id=request.tool_call["id"],
            status="error",
        )


class TaskSummarizationMiddleware(SummarizationMiddleware):
    """Summarizes old messages but keeps the first one, the task, verbatim."""

    def before_model(self, state, runtime):
        update = super().before_model(state, runtime)
        if update:
            # Index 0 is the RemoveMessage that clears the history.
            update["messages"].insert(1, state["messages"][0])
        return update


def create_context_middleware(
    model: BaseChatModel,
    context_window: int,
    summarization: type[SummarizationMiddleware] = TaskSummarizationMiddleware,
) -> list[AgentMiddleware[Any, Any]]:
    return [
        # A quarter of the window at 2 chars/token, since code and logs tokenize poorly.
        ToolOutputLimitMiddleware(max_chars=context_window // 2),
        # Runs on the result before the limit, which could cut a secret in half
        SecretRedactionMiddleware(),
        summarization(
            model=model,
            # The other half is for new tool output, the response, and the prompt and
            # tool schemas, which the trigger's estimate may not include.
            trigger=("tokens", context_window // 2),
            keep=("tokens", context_window // 4),
            # The default only summarizes the last 4,000 tokens of the old messages.
            trim_tokens_to_summarize=None,
        ),
    ]
