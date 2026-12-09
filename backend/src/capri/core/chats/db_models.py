from sqlalchemy import CheckConstraint, Index, text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.orm import Base, JSONText


class Chat(Base):
    __tablename__ = "chats"
    __table_args__ = (
        CheckConstraint("json_valid(repos)"),
        CheckConstraint("json_valid(history)"),
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    title: Mapped[str]
    repo: Mapped[str | None]
    repos: Mapped[list[str]] = mapped_column(JSONText, server_default="[]")
    base_branch: Mapped[str | None]
    model: Mapped[str]
    history: Mapped[list[dict]] = mapped_column(JSONText, server_default="[]")
    """The agent's messages, including tool calls."""
    created_at: Mapped[str]
    updated_at: Mapped[str]


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')"),
        CheckConstraint("json_valid(steps)"),
        Index("chat_messages_chat_id", "chat_id"),
        # Each chat can only have one unfinished reply
        Index(
            "chat_messages_unfinished",
            "chat_id",
            unique=True,
            sqlite_where=text("status IN ('pending', 'running', 'cancelling')"),
        ),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    chat_id: Mapped[str]
    role: Mapped[str]
    content: Mapped[str]
    status: Mapped[str]
    steps: Mapped[list[str]] = mapped_column(JSONText, server_default="[]")
    in_history: Mapped[bool] = mapped_column(server_default="0")
    created_at: Mapped[str]
