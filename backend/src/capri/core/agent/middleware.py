"""How the agent runs its tools, as backend-go's runTool does."""

import json
import logging
from collections.abc import Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain.messages import AIMessage, ToolCall, ToolMessage
from langgraph.errors import GraphBubbleUp
from langgraph.prebuilt.tool_node import ToolCallRequest
from langgraph.types import Command

from ..security.redaction import PLACEHOLDER, redact, redact_values
from .binding import ToolBinding
from .context import AgentContext

logger = logging.getLogger(__name__)

INVALID_CALLS = "capri_invalid_tool_calls"
"""additional_kwargs of a model's message: the errors of its calls whose arguments
weren't valid JSON, by call ID."""

Confirm = Callable[[ToolCall], bool]
"""Asks the user whether a tool call can go ahead."""


def truncate_tool_output(text: str, max_chars: int) -> str:
    """Keeps the start and end of output that's over the limit."""
    if len(text) <= max_chars or max_chars <= 0:
        return text
    head = max_chars // 2
    tail = max_chars - head
    return (
        f"{text[:head]}\n\n"
        f"[{len(text) - max_chars} characters omitted. Narrow the command or request "
        "to see them, e.g. with grep, head, sed -n, or pagination.]\n\n"
        f"{text[len(text) - tail :]}"
    )


def content_text(message: ToolMessage) -> str:
    # GitHub responses such as directory listings can pass for content blocks
    if isinstance(message.content, str):
        return message.content
    return json.dumps(message.content, ensure_ascii=False)


def secret_values(context: AgentContext | None) -> list[str]:
    """What the sandbox's commands find in their environment."""
    if context is None:
        return []
    return [secret.value for secret in context.secrets if secret.value]


class ToolRunMiddleware(AgentMiddleware[Any, Any]):
    """Answers every tool call, so a failed one is the model's to handle rather than
    the end of the work: an unknown tool, arguments that aren't JSON, a refused
    confirmation or an error. Removes secrets from the output and keeps it within the
    tool calls' share of the context window."""

    def __init__(
        self, context_window: int, confirm: Callable[[], Confirm | None] = lambda: None
    ):
        super().__init__()
        self._context_window = context_window
        self._confirm = confirm

    def after_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        """Calls whose arguments aren't JSON go to the tools too, which answer them,
        since the model needs a result for each."""
        message = state["messages"][-1]
        if not isinstance(message, AIMessage) or not message.invalid_tool_calls:
            return None
        invalid = {
            call["id"] or "": call.get("error") or "invalid JSON"
            for call in message.invalid_tool_calls
        }
        calls = [
            {
                "id": call["id"] or "",
                "name": call["name"] or "",
                "args": {"input": call["args"] or ""},
                "type": "tool_call",
            }
            for call in message.invalid_tool_calls
        ]
        fixed = message.model_copy(
            update={
                "tool_calls": [*message.tool_calls, *calls],
                "invalid_tool_calls": [],
                "additional_kwargs": message.additional_kwargs
                | {INVALID_CALLS: invalid},
            }
        )
        return {"messages": [fixed]}

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[Any]],
    ) -> ToolMessage | Command[Any]:
        call = request.tool_call
        context = getattr(request.runtime, "context", None)

        def message(content: str, failed: bool) -> ToolMessage:
            return ToolMessage(
                content,
                name=call["name"],
                tool_call_id=call["id"],
                status="error" if failed else "success",
            )

        last = request.state["messages"][-1] if request.state else None
        invalid = (
            last.additional_kwargs.get(INVALID_CALLS, {})
            if isinstance(last, AIMessage)
            else {}
        )
        if call["id"] in invalid:
            return message(
                f"Error: the arguments aren't valid JSON: {invalid[call['id']]}", True
            )
        # Otherwise, the agent could replace a real secret with the placeholder
        if PLACEHOLDER in json.dumps(call["args"], default=str):
            return message(
                f"Not run: {PLACEHOLDER} stands for a hidden value, so it can't be used"
                " in a tool call. Keep the real value by only editing the text around"
                " it, or ask the user for help.",
                True,
            )
        tool = request.tool
        if tool is None:
            return message(f"Error: there's no tool called {call['name']}", True)

        if isinstance(tool, ToolBinding) and tool.needs_confirmation:
            confirm = self._confirm()
            if confirm is not None:
                try:
                    confirmed = confirm(call)
                except GraphBubbleUp:
                    raise
                except Exception as e:  # noqa: BLE001
                    return message(f"Error: {e}", True)
                if not confirmed:
                    return message(
                        "The user cancelled this action. Don't try it again unless"
                        " the user asks.",
                        False,
                    )

        try:
            if isinstance(tool, ToolBinding):
                output = tool.run_fn(context, call["args"])  # ty: ignore[invalid-argument-type]
                failed = False
            else:
                result = handler(request)
                if not isinstance(result, ToolMessage):
                    return result
                output, failed = content_text(result), result.status == "error"
        except GraphBubbleUp:
            raise
        except Exception as e:  # noqa: BLE001
            # Not logger.exception, since its message could have secrets
            logger.info("Tool %s failed (%s)", call["name"], type(e).__name__)
            return message(f"Error: {e}", True)

        # Remove secrets before the model, and the logs, see it. The saved ones too,
        # since a command may print one in a format redact doesn't know
        output = redact(redact_values(output, secret_values(context)))
        calls = len(last.tool_calls) if isinstance(last, AIMessage) else 1
        max_chars = self._context_window // 2 // max(calls, 1)
        return message(truncate_tool_output(output, max_chars), failed)
