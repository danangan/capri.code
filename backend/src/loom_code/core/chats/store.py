import uuid
from dataclasses import dataclass

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from ..database.orm import contains, now, rowid
from ..database.store import Store, rows_changed
from .models import MAX_TITLE_CHARS, ChatRequest, ReplyStatus
from .tables import Chat, ChatMessage


def default_title(message: str) -> str:
    return message.splitlines()[0][:MAX_TITLE_CHARS]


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


class ChatStore(Store):
    """Stores chats and their messages."""

    def create_chat(self, request: ChatRequest) -> str:
        """Without the message, which ChatService.reply adds"""
        chat_id = str(uuid.uuid4())
        created_at = now()
        with self._session() as session:
            session.add(
                Chat(
                    id=chat_id,
                    title=default_title(request.message),
                    repo=request.repo,
                    repos=request.repos,
                    base_branch=request.base_branch if request.repo else None,
                    model=request.model,
                    created_at=created_at,
                    updated_at=created_at,
                )
            )
        return chat_id

    def get_context(self, chat_id: str) -> ChatContext | None:
        with self._session() as session:
            chat = session.get(Chat, chat_id)
            if chat is None:
                return None
            new_messages = session.execute(
                select(ChatMessage.role, ChatMessage.content)
                .where(ChatMessage.chat_id == chat_id, ~ChatMessage.in_history)
                .order_by(ChatMessage.id)
            ).mappings()
            return ChatContext(
                chat_id=chat_id,
                repo=chat.repo,
                repos=chat.repos,
                base_branch=chat.base_branch,
                model=chat.model,
                history=chat.history,
                new_messages=[dict(m) for m in new_messages],
            )

    def add_reply(
        self,
        chat_id: str,
        message: str,
        content: str,
        steps: list[str],
        history: list[dict],
    ):
        """Saves the message and its reply. The history now covers all messages."""
        with self._session() as session:
            _add_messages(
                session, chat_id, message, content, ReplyStatus.SUCCESS, steps
            )
            rows_changed(
                session,
                update(ChatMessage)
                .where(ChatMessage.chat_id == chat_id)
                .values(in_history=True),
            )
            _update_chat(session, chat_id, history=history, updated_at=now())

    def add_failed_reply(
        self, chat_id: str, message: str, error: str, steps: list[str]
    ):
        with self._session() as session:
            _add_messages(session, chat_id, message, error, ReplyStatus.FAILED, steps)
            _update_chat(session, chat_id, updated_at=now())

    def list_chats(
        self,
        limit: int,
        offset: int = 0,
        search: str = "",
        has_repo: bool | None = None,
    ) -> dict:
        """Returns a page of matching chats, latest activity first, and the total number
        of them. Searches the title and repo."""
        query = select(Chat.id, Chat.title, Chat.repo, Chat.updated_at).where(
            contains(search, Chat.title, Chat.repo)
        )
        if has_repo is not None:
            query = query.where(
                Chat.repo.is_not(None) if has_repo else Chat.repo.is_(None)
            )
        order = (Chat.updated_at.desc(), rowid(Chat).desc())
        return self._get_page(query, order, limit, offset)

    def update_model(self, chat_id: str, model: str) -> bool:
        with self._session() as session:
            return _update_chat(session, chat_id, model=model, updated_at=now())

    def rename_chat(self, chat_id: str, title: str) -> bool:
        with self._session() as session:
            return _update_chat(session, chat_id, title=title)

    def replace_title(self, chat_id: str, old: str, new: str) -> bool:
        """Returns False if the title isn't `old` anymore, e.g. because the user
        renamed the chat."""
        with self._session() as session:
            statement = (
                update(Chat)
                .where(Chat.id == chat_id, Chat.title == old)
                .values(title=new)
            )
            return rows_changed(session, statement) > 0

    def get_chat(self, chat_id: str) -> dict | None:
        with self._session() as session:
            chat = session.execute(
                select(
                    Chat.id,
                    Chat.title,
                    Chat.repo,
                    Chat.repos,
                    Chat.base_branch,
                    Chat.model,
                    Chat.created_at,
                    Chat.updated_at,
                ).where(Chat.id == chat_id)
            ).first()
            messages = session.execute(
                select(
                    ChatMessage.id,
                    ChatMessage.role,
                    ChatMessage.content,
                    ChatMessage.status,
                    ChatMessage.steps,
                    ChatMessage.created_at,
                )
                .where(ChatMessage.chat_id == chat_id)
                .order_by(ChatMessage.id)
            ).mappings()
            if chat is None:
                return None
            return dict(chat._mapping) | {"messages": [dict(m) for m in messages]}

    def delete_chat(self, chat_id: str) -> bool:
        """Returns False if the chat doesn't exist."""
        with self._session() as session:
            if not rows_changed(session, delete(Chat).where(Chat.id == chat_id)):
                return False
            rows_changed(
                session, delete(ChatMessage).where(ChatMessage.chat_id == chat_id)
            )
        return True


def _add_messages(
    session: Session,
    chat_id: str,
    message: str,
    content: str,
    status: ReplyStatus,
    steps: list[str],
):
    session.add_all(
        [
            ChatMessage(
                chat_id=chat_id,
                role="user",
                content=message,
                status=ReplyStatus.SUCCESS,
                created_at=now(),
            ),
            ChatMessage(
                chat_id=chat_id,
                role="assistant",
                content=content,
                status=status,
                steps=steps,
                created_at=now(),
            ),
        ]
    )


def _update_chat(session: Session, chat_id: str, **values) -> bool:
    """Returns False if it doesn't exist."""
    statement = update(Chat).where(Chat.id == chat_id).values(**values)
    return rows_changed(session, statement) > 0
