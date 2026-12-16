"""An agent's messages as backend-go saves them, in chats.history and runs.history, so
either backend can continue what the other started. Each is a JSON object with role
and content, and, when set: reasoning, tool_calls ({id, name, args as JSON text,
error}), tool_call_id, name, failed, input_tokens and output_tokens."""

import json

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

_ROLES = {"human": "user", "ai": "assistant", "system": "system", "tool": "tool"}


def to_history(messages: list[BaseMessage]) -> list[dict]:
    return [_to_dict(message) for message in messages]


def from_history(history: list[dict]) -> list[BaseMessage]:
    return [_from_dict(message) for message in history]


def _to_dict(message: BaseMessage) -> dict:
    saved: dict = {"role": _ROLES.get(message.type, message.type)}
    saved["content"] = message.text
    if isinstance(message, AIMessage):
        if message.name:
            saved["name"] = message.name
        if reasoning := message.additional_kwargs.get("reasoning"):
            saved["reasoning"] = reasoning
        if message.tool_calls:
            saved["tool_calls"] = [
                {
                    "id": call["id"] or "",
                    "name": call["name"],
                    "args": json.dumps(call["args"], separators=(",", ":")),
                }
                for call in message.tool_calls
            ]
        if usage := message.usage_metadata:
            if usage["input_tokens"]:
                saved["input_tokens"] = usage["input_tokens"]
            if usage["output_tokens"]:
                saved["output_tokens"] = usage["output_tokens"]
    elif isinstance(message, ToolMessage):
        saved["tool_call_id"] = message.tool_call_id
        if message.name:
            saved["name"] = message.name
        if message.status == "error":
            saved["failed"] = True
    return saved


def _from_dict(saved: dict) -> BaseMessage:
    role, content = saved.get("role"), saved.get("content") or ""
    if role == "assistant":
        kwargs = {"reasoning": saved["reasoning"]} if saved.get("reasoning") else {}
        message = AIMessage(
            content,
            tool_calls=[_tool_call(call) for call in saved.get("tool_calls") or []],
            additional_kwargs=kwargs,
            name=saved.get("name") or None,
        )
        input_tokens = saved.get("input_tokens") or 0
        output_tokens = saved.get("output_tokens") or 0
        if input_tokens or output_tokens:
            message.usage_metadata = {
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "total_tokens": input_tokens + output_tokens,
            }
        return message
    if role == "tool":
        return ToolMessage(
            content,
            tool_call_id=saved.get("tool_call_id") or "",
            name=saved.get("name") or None,
            status="error" if saved.get("failed") else "success",
        )
    if role == "system":
        return SystemMessage(content)
    return HumanMessage(content)


def _tool_call(call: dict) -> dict:
    """Arguments that aren't a JSON object, as a model can write, are kept as text."""
    try:
        args = json.loads(call.get("args") or "{}")
    except ValueError:
        args = None
    if not isinstance(args, dict):
        args = {"input": call.get("args") or ""}
    return {"id": call.get("id") or "", "name": call.get("name") or "", "args": args}
