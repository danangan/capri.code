from sqlalchemy.orm import Mapped, mapped_column

from ..db.orm import Base, JSONText


class Chat(Base):
    __tablename__ = "chats"

    id: Mapped[str] = mapped_column(primary_key=True)
    title: Mapped[str]
    repo: Mapped[str | None]
    repos: Mapped[list[str]] = mapped_column(JSONText, server_default="[]")
    base_branch: Mapped[str | None]
    model: Mapped[str]
    history: Mapped[list[dict]] = mapped_column(JSONText, server_default="[]")
    """The agent's messages, including tool calls."""
    input_tokens: Mapped[int] = mapped_column(server_default="0")
    output_tokens: Mapped[int] = mapped_column(server_default="0")
    context_tokens: Mapped[int] = mapped_column(server_default="0")
    pinned: Mapped[bool] = mapped_column(server_default="0")
    pinned_at: Mapped[str | None]
    created_at: Mapped[str]
    updated_at: Mapped[str]


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    chat_id: Mapped[str]
    role: Mapped[str]
    content: Mapped[str]
    status: Mapped[str]
    steps: Mapped[list[str]] = mapped_column(JSONText, server_default="[]")
    in_history: Mapped[bool] = mapped_column(server_default="0")
    created_at: Mapped[str]
