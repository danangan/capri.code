from collections.abc import Iterable, Iterator

from langchain.messages import AIMessage, ToolMessage
from langchain_core.messages import BaseMessage


def _to_log(message: BaseMessage) -> dict:
    if message.additional_kwargs.get("lc_source") == "summarization":
        return {"type": "summary", "content": str(message.text)}

    log: dict = {"type": message.type, "content": str(message.text)}
    if isinstance(message, AIMessage):
        log["reasoning"] = "\n\n".join(
            block.get("reasoning", "")
            for block in message.content_blocks
            if block["type"] == "reasoning"
        )
        log["tool_calls"] = [
            {"id": call["id"], "name": call["name"], "args": call["args"]}
            for call in message.tool_calls
        ] + [
            # args is the text that couldn't be parsed
            {
                "id": call["id"],
                "name": call["name"],
                "args": call["args"],
                "error": call["error"],
            }
            for call in message.invalid_tool_calls
        ]
        if usage := message.usage_metadata:
            log["input_tokens"] = usage["input_tokens"]
            log["output_tokens"] = usage["output_tokens"]
    elif isinstance(message, ToolMessage):
        log["name"] = message.name
        log["tool_call_id"] = message.tool_call_id
        log["failed"] = message.status == "error"
    return log


class MessageLogger:
    """Logs each message once. Summarizing removes messages from the agent's history,
    but the ones it keeps have the same ID."""

    def __init__(self):
        self._logged: set[str | None] = set()

    def new_logs(self, messages: Iterable[BaseMessage]) -> Iterator[dict]:
        for message in messages:
            if message.id not in self._logged:
                self._logged.add(message.id)
                yield _to_log(message)
