import uuid

from sqlalchemy import delete, literal_column, select, update
from sqlalchemy.orm import Session

from ..db.orm import contains, now, rowid
from ..db.store import BaseStore, Page, Row, rows_changed
from .db_models import Chat, ChatMessage
from .dto import MAX_TITLE_CHARS, ChatContext, ReplyStatus

# The start of a chat's latest message that isn't an error. Lists show one line of it.
_PREVIEW = literal_column(
    "(SELECT substr(content, 1, 200) FROM chat_messages"
    " WHERE chat_messages.chat_id = chats.id AND content != ''"
    f" AND status = '{ReplyStatus.SUCCESS}'"
    " ORDER BY chat_messages.id DESC LIMIT 1)"
).label("preview")

_CHAT_COLUMNS = (
    Chat.id,
    Chat.title,
    Chat.repo,
    Chat.repos,
    Chat.base_branch,
    Chat.model,
    Chat.pinned,
    Chat.pinned_at,
    Chat.input_tokens,
    Chat.output_tokens,
    Chat.context_tokens,
    Chat.created_at,
    Chat.updated_at,
)
_MESSAGE_COLUMNS = (
    ChatMessage.id,
    ChatMessage.role,
    ChatMessage.content,
    ChatMessage.status,
    ChatMessage.steps,
    ChatMessage.created_at,
)


def default_title(message: str) -> str:
    return message.split("\n", 1)[0][:MAX_TITLE_CHARS]


class ChatStore(BaseStore):
    """Stores chats and their messages."""

    def create_chat(
        self, message: str, repos: list[str], base_branch: str, model: str
    ) -> str:
        """Without the message, which ChatService.reply adds."""
        chat_id = str(uuid.uuid4())
        created_at = now()
        with self._session() as session:
            session.add(
                Chat(
                    id=chat_id,
                    title=default_title(message),
                    repo=repos[0] if repos else None,
                    repos=list(repos),
                    base_branch=base_branch if repos and base_branch else None,
                    model=model,
                    history=[],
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
                repos=chat.repos or [],
                base_branch=chat.base_branch,
                model=chat.model,
                history=chat.history or [],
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
        self,
        chat_id: str,
        message: str,
        error: str,
        steps: list[str],
        status: ReplyStatus = ReplyStatus.FAILED,
    ):
        with self._session() as session:
            _add_messages(session, chat_id, message, error, status, steps)
            _update_chat(session, chat_id, updated_at=now())

    def add_usage(
        self, chat_id: str, input_tokens: int, output_tokens: int, context_tokens: int
    ):
        """Adds model calls' tokens. A context of 0 keeps the saved one."""
        values: dict = {
            "input_tokens": Chat.input_tokens + input_tokens,
            "output_tokens": Chat.output_tokens + output_tokens,
        }
        if context_tokens > 0:
            values["context_tokens"] = context_tokens
        with self._session() as session:
            _update_chat(session, chat_id, **values)

    def list_chats(
        self,
        limit: int,
        offset: int = 0,
        search: str = "",
        has_repo: bool | None = None,
        pinned: bool | None = None,
    ) -> Page[Row]:
        """A page of matching chats, latest activity first, and the total. Searches the
        title and every repository: `repos` is JSON text, so a substring of it matches
        any of them."""
        query = select(
            Chat.id,
            Chat.title,
            Chat.repo,
            Chat.pinned,
            Chat.pinned_at,
            Chat.updated_at,
            _PREVIEW,
        ).where(contains(search, Chat.title, Chat.repo, Chat.repos))
        if has_repo is not None:
            query = query.where(
                Chat.repo.is_not(None) if has_repo else Chat.repo.is_(None)
            )
        if pinned is not None:
            query = query.where(Chat.pinned == pinned)
        order = (Chat.updated_at.desc(), rowid(Chat).desc())
        page = self._get_page(query, order, limit, offset)
        for item in page["items"]:
            item["pinned"] = bool(item["pinned"])
        return page

    def update_model(self, chat_id: str, model: str) -> bool:
        with self._session() as session:
            return _update_chat(session, chat_id, model=model, updated_at=now())

    def update_repos(self, chat_id: str, repos: list[str], base_branch: str) -> bool:
        with self._session() as session:
            return _update_chat(
                session,
                chat_id,
                repo=repos[0] if repos else None,
                repos=list(repos),
                base_branch=base_branch if repos else None,
                updated_at=now(),
            )

    def rename_chat(self, chat_id: str, title: str) -> bool:
        with self._session() as session:
            return _update_chat(session, chat_id, title=title)

    def set_pinned(self, chat_id: str, pinned: bool) -> bool:
        """Returns False if the chat doesn't exist."""
        with self._session() as session:
            return _update_chat(
                session, chat_id, pinned=pinned, pinned_at=now() if pinned else None
            )

    def set_pinned_at(self, chat_id: str, pinned_at: str):
        """The order of a pinned chat among the pinned ones."""
        with self._session() as session:
            rows_changed(
                session,
                update(Chat)
                .where(Chat.id == chat_id, Chat.pinned)
                .values(pinned_at=pinned_at),
            )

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
        """The chat with its messages, without the agent's history."""
        with self._session() as session:
            chat = session.execute(
                select(*_CHAT_COLUMNS).where(Chat.id == chat_id)
            ).first()
            if chat is None:
                return None
            messages = session.execute(
                select(*_MESSAGE_COLUMNS)
                .where(ChatMessage.chat_id == chat_id)
                .order_by(ChatMessage.id)
            ).mappings()
            return _chat_json(dict(chat._mapping)) | {
                "messages": [_message_json(dict(m)) for m in messages]
            }

    def delete_chat(self, chat_id: str) -> bool:
        """Returns False if the chat doesn't exist."""
        with self._session() as session:
            if not rows_changed(session, delete(Chat).where(Chat.id == chat_id)):
                return False
            rows_changed(
                session, delete(ChatMessage).where(ChatMessage.chat_id == chat_id)
            )
        return True


def _chat_json(chat: dict) -> dict:
    """In backend-go's field order, with the model's context window, which isn't
    stored."""
    return {
        "id": chat["id"],
        "title": chat["title"],
        "repo": chat["repo"],
        "repos": chat["repos"] or [],
        "base_branch": chat["base_branch"],
        "model": chat["model"],
        "pinned": bool(chat["pinned"]),
        "pinned_at": chat["pinned_at"],
        "input_tokens": chat["input_tokens"],
        "output_tokens": chat["output_tokens"],
        "context_tokens": chat["context_tokens"],
        "context_window": 0,
        "created_at": chat["created_at"],
        "updated_at": chat["updated_at"],
    }


def _message_json(message: dict) -> dict:
    return message | {"steps": message["steps"] or []}


def _add_messages(
    session: Session,
    chat_id: str,
    message: str,
    content: str,
    status: ReplyStatus,
    steps: list[str],
):
    created_at = now()
    session.add_all(
        [
            ChatMessage(
                chat_id=chat_id,
                role="user",
                content=message,
                status=ReplyStatus.SUCCESS,
                steps=[],
                created_at=created_at,
            ),
            ChatMessage(
                chat_id=chat_id,
                role="assistant",
                content=content,
                status=status,
                steps=list(steps),
                created_at=created_at,
            ),
        ]
    )


def _update_chat(session: Session, chat_id: str, **values) -> bool:
    """Returns False if it doesn't exist."""
    statement = update(Chat).where(Chat.id == chat_id).values(**values)
    return rows_changed(session, statement) > 0
