"""A run's log: each message as backend-go logs it, from its saved form."""

from collections import Counter
from collections.abc import Iterable

_TYPES = {"assistant": "ai", "user": "human", "tool": "tool", "system": "system"}


def to_log(message: dict) -> dict:
    """`message` is as llm.history saves it."""
    content = message.get("content") or ""
    if message.get("name") == "summary":
        return {"type": "summary", "content": content}
    role = message.get("role") or ""
    log: dict = {"type": _TYPES.get(role, role), "content": content}
    if role == "assistant":
        log["reasoning"] = message.get("reasoning") or ""
        log["tool_calls"] = [
            {
                "id": call.get("id") or "",
                "name": call.get("name") or "",
                "args": call.get("args") or "",
            }
            for call in message.get("tool_calls") or []
        ]
        if message.get("input_tokens"):
            log["input_tokens"] = message["input_tokens"]
        if message.get("output_tokens"):
            log["output_tokens"] = message["output_tokens"]
    elif role == "tool":
        log["name"] = message.get("name") or ""
        log["tool_call_id"] = message.get("tool_call_id") or ""
        log["failed"] = bool(message.get("failed"))
    return log


def _fingerprint(message: dict) -> str:
    calls = ",".join(
        f"{call.get('id') or ''}:{call.get('name') or ''}"
        for call in message.get("tool_calls") or []
    )
    failed = "true" if message.get("failed") else "false"
    return "|".join(
        [
            message.get("role") or "",
            message.get("name") or "",
            message.get("tool_call_id") or "",
            calls,
            failed,
            message.get("content") or "",
        ]
    )


class MessageLogger:
    """Logs each message once. Summarizing removes messages from the agent's history,
    but the ones it keeps have the same content."""

    def __init__(self):
        self._seen: Counter[str] = Counter()

    def mark(self, messages: Iterable[dict]):
        """Records messages as logged, such as a resumed run's history, which was
        logged before the interruption."""
        for message in messages:
            self._seen[_fingerprint(message)] += 1

    def new_logs(self, messages: Iterable[dict]) -> list[dict]:
        logs = []
        for message in messages:
            key = _fingerprint(message)
            self._seen[key] += 1
            if self._seen[key] == 1:
                logs.append(to_log(message))
        return logs
