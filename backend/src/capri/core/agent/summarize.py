"""Replaces the older messages with a summary once they fill half the context window,
as backend-go does."""

import json
import logging
from collections.abc import Mapping
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain.chat_models import BaseChatModel
from langchain.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.messages import BaseMessage, RemoveMessage
from langgraph.graph.message import REMOVE_ALL_MESSAGES

logger = logging.getLogger(__name__)

# Per message in the summarizer's transcript. Tool output can be re-run, so it gets less.
SUMMARY_TOOL_CHARS = 2000
SUMMARY_MESSAGE_CHARS = 6000

# A summary aims for a sixteenth of the window, and is cut at an eighth. With the newest
# quarter kept, a longer one would bring the conversation back to the half that starts
# summarizing.
SUMMARY_TARGET_SHARE = 16
SUMMARY_MAX_SHARE = 8
MIN_SUMMARY_TOKENS = 256

SUMMARY_PROMPT = (
    "Summarize the conversation so far for an AI agent that continues it. Keep the"
    " user's goal, decisions, files changed, commands run and their outcomes, and"
    " anything unfinished. Only state what the transcript shows. Messages in it may be"
    " cut short, so don't fill in file contents, command output or results you can't"
    " see. Name the files and commands to re-read or re-run for details. Use at most"
    " about {words} words, and fewer if the transcript needs less. Don't add new"
    " instructions."
)
SUMMARY_HEADER = (
    "[Summary of the earlier conversation. It leaves out file contents and tool output:"
    " re-read or re-run anything you need exactly.]\n\n"
)
SUMMARY_NAME = "summary"

_ROLES = {"human": "user", "ai": "assistant", "system": "system", "tool": "tool"}


def summary_words(context_window: int) -> int:
    """At about 3 words per 4 tokens."""
    return max(context_window // SUMMARY_TARGET_SHARE, MIN_SUMMARY_TOKENS) * 3 // 4


def _reasoning(message: BaseMessage) -> str:
    return str(message.additional_kwargs.get("reasoning") or "")


def _args(call: Mapping[str, Any]) -> str:
    return json.dumps(call["args"], separators=(",", ":"))


def estimate_tokens(messages: list[BaseMessage]) -> int:
    """2 characters per token, since code and logs tokenize poorly."""
    characters = 0
    for message in messages:
        characters += len(message.text) + len(_reasoning(message))
        if isinstance(message, AIMessage):
            characters += sum(len(_args(call)) for call in message.tool_calls)
    return characters // 2


def clip(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    head = max_chars // 2
    return (
        f"{text[:head]}\n[... {len(text) - max_chars} characters cut ...]\n"
        f"{text[len(text) - (max_chars - head) :]}"
    )


def summary_transcript(messages: list[BaseMessage], max_chars: int) -> str:
    """Shortens each message, then leaves out the oldest ones until it fits in
    max_chars. An earlier summary is always kept, since it covers everything before."""
    entries = []
    for message in messages:
        role = _ROLES.get(message.type, message.type)
        limit = SUMMARY_TOOL_CHARS if role == "tool" else SUMMARY_MESSAGE_CHARS
        entry = f"{role}: {clip(message.text, limit)}\n"
        if isinstance(message, AIMessage):
            for call in message.tool_calls:
                entry += f"tool call {call['name']}({clip(_args(call), SUMMARY_TOOL_CHARS)})\n"
        entries.append(entry)

    pinned = ""
    if messages and messages[0].name == SUMMARY_NAME:
        pinned, entries = entries[0], entries[1:]
    total = len(pinned)
    first = len(entries)
    while first > 0 and total + len(entries[first - 1]) <= max_chars:
        total += len(entries[first - 1])
        first -= 1
    if first == len(entries) and first > 0:
        first -= 1
    transcript = pinned
    if first > 0:
        transcript += f"[{first} earlier messages left out]\n"
    return transcript + "".join(entries[first:])


class SummarizationMiddleware(AgentMiddleware[Any, Any]):
    def __init__(
        self,
        model: BaseChatModel,
        context_window: int,
        system_prompt: str,
        keep_first: bool = False,
    ):
        """`keep_first` keeps the first message, a task's instructions, verbatim."""
        super().__init__()
        self._model = model
        self._context_window = context_window
        self._system_prompt = system_prompt
        self._keep_first = keep_first

    def before_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        messages = state["messages"]
        summarized = self.summarize_if_needed(messages)
        if summarized is messages:
            return None
        return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *summarized]}

    def summarize_if_needed(self, messages: list[BaseMessage]) -> list[BaseMessage]:
        window = self._context_window
        if (
            window <= 0
            or estimate_tokens(messages) + len(self._system_prompt) // 2 < window // 2
        ):
            return messages
        keep_tokens = window // 4
        kept = 0
        start = len(messages)
        while start > 0:
            message_tokens = estimate_tokens(messages[start - 1 : start])
            if kept + message_tokens > keep_tokens:
                break
            kept += message_tokens
            start -= 1
        first = 1 if self._keep_first and messages else 0
        # Tool results must follow the call that asked for them
        while (
            start < len(messages)
            and start > first
            and isinstance(messages[start], ToolMessage)
        ):
            start -= 1
        if start <= first:
            return messages
        summary = self.summarize(messages[first:start])
        if not summary:
            return messages
        return [
            *messages[:first],
            AIMessage(SUMMARY_HEADER + summary, name=SUMMARY_NAME),
            *messages[start:],
        ]

    def summarize(self, messages: list[BaseMessage]) -> str:
        window = self._context_window
        try:
            answer = self._model.invoke(
                [
                    SystemMessage(SUMMARY_PROMPT.format(words=summary_words(window))),
                    # About half the window, at 2 characters per token, so it fits
                    HumanMessage(summary_transcript(messages, window)),
                ]
            )
        except Exception as e:  # noqa: BLE001
            logger.warning("Couldn't summarize the conversation (%s)", type(e).__name__)
            return ""
        max_chars = max(window // SUMMARY_MAX_SHARE, MIN_SUMMARY_TOKENS) * 2
        return clip(str(answer.text).strip(), max_chars)
