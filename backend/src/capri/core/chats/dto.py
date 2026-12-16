from dataclasses import dataclass
from enum import StrEnum

MAX_TITLE_CHARS = 80


class ReplyStatus(StrEnum):
    SUCCESS = "success"
    FAILED = "failed"
    INTERRUPTED = "interrupted"
    """The API stopped during it."""


@dataclass(frozen=True)
class ChatRepos:
    repos: list[str]
    base_branch: str


@dataclass(frozen=True)
class NewChat(ChatRepos):
    message: str
    model: str


@dataclass(frozen=True)
class ChatContext:
    """What the agent needs to reply in a chat."""

    chat_id: str
    repo: str | None
    repos: list[str]
    base_branch: str | None
    model: str
    history: list[dict]
    """The agent's messages, including tool calls, from its earlier replies."""
    new_messages: list[dict]
    """Messages the history doesn't cover: those of failed replies."""
