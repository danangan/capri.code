import json
from collections.abc import Generator

import anyio
from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from starlette.concurrency import iterate_in_threadpool

from ...chats.dto import MAX_TITLE_CHARS, ChatRepos, NewChat
from ...chats.service import ChatBusyError, ChatNotFoundError, ChatService
from ...tasks.task_fields import valid_repo
from .common import ValidationFailed, pagination, query_bool


class ChatMessageBody(BaseModel):
    message: str = ""


class ChatReposBody(BaseModel):
    repos: list[str] | None = None
    base_branch: str = ""

    def to_dto(self) -> ChatRepos:
        repos = _valid_repos(self.repos or [])
        return ChatRepos(repos=repos, base_branch=self.base_branch.strip() or "main")


class ChatBody(ChatReposBody):
    message: str = ""
    repo: str | None = None
    model: str = ""

    def to_dto(self) -> NewChat:
        message = _message(self.message)
        repos = self.repos or ([self.repo] if self.repo is not None else [])
        repos = _valid_repos(repos)
        if not self.model.strip():
            raise ValidationFailed("model must not be empty")
        return NewChat(
            message=message,
            repos=repos,
            base_branch=self.base_branch.strip() or "main",
            model=self.model.strip(),
        )


class ChatTitleBody(BaseModel):
    title: str = ""


class ConfirmationBody(BaseModel):
    confirmed: bool = False


class BulkDeleteChatBody(BaseModel):
    ids: list[str] = []


def _message(message: str) -> str:
    if not (message := message.strip()):
        raise ValidationFailed("message must not be empty")
    return message


def _valid_repos(repos: list[str]) -> list[str]:
    if not all(valid_repo(repo) for repo in repos):
        raise ValidationFailed("repo must be owner/name")
    return repos


def _found(chat: dict | None) -> dict:
    if chat is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chat not found")
    return chat


def _stream(chunks: Generator[dict]) -> StreamingResponse:
    """In OpenAI's format: server-sent events with the chunks, then [DONE]."""

    async def events():
        try:
            async for chunk in iterate_in_threadpool(chunks):
                yield f"data: {json.dumps(chunk, separators=(',', ':'))}\n\n"
            yield "data: [DONE]\n\n"
        finally:
            # Also when the client disconnects, which stops the reply and waits for it
            # to be saved
            with anyio.CancelScope(shield=True):
                await anyio.to_thread.run_sync(chunks.close)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )


def _replying(start) -> StreamingResponse:
    try:
        return _stream(start())
    except ChatBusyError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
    except ChatNotFoundError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from None


def create_chat_router(chat_service: ChatService) -> APIRouter:
    """Replies stream as OpenAI chat.completion.chunk server-sent events, see
    ChatService.reply. Closing the connection stops the reply."""
    router = APIRouter(prefix="/chats")

    @router.post("")
    def create_chat(body: ChatBody):
        chat = body.to_dto()
        return _replying(lambda: chat_service.create_chat(chat))

    @router.get("")
    def list_chats(request: Request):
        limit, offset = pagination(request)
        search = request.query_params.get("search", "")
        # In bytes, as backend-go counts them
        if len(search.encode()) > 200:
            raise ValidationFailed("search must be at most 200 characters")
        return chat_service.list_chats(
            limit,
            offset,
            search.strip(),
            query_bool(request, "has_repo"),
            query_bool(request, "pinned"),
        )

    @router.get("/{chat_id}")
    def get_chat(chat_id: str):
        return _found(chat_service.get_chat(chat_id))

    @router.patch("/{chat_id}/model")
    def update_chat_model(chat_id: str, request: Request):
        if not (model := request.query_params.get("model", "").strip()):
            raise ValidationFailed("model must not be empty")
        return _found(chat_service.update_model(chat_id, model))

    @router.patch("/{chat_id}/repos")
    def update_chat_repos(chat_id: str, body: ChatReposBody):
        return _found(chat_service.update_repos(chat_id, body.to_dto()))

    @router.post("/{chat_id}/pin")
    def pin_chat(chat_id: str):
        return _found(chat_service.set_pinned(chat_id, True))

    @router.post("/{chat_id}/unpin")
    def unpin_chat(chat_id: str):
        return _found(chat_service.set_pinned(chat_id, False))

    @router.patch("/{chat_id}/title")
    def rename_chat(chat_id: str, body: ChatTitleBody):
        title = body.title.strip()
        # In bytes, as backend-go counts them
        if not title or len(title.encode()) > MAX_TITLE_CHARS:
            raise ValidationFailed(
                f"title must be between 1 and {MAX_TITLE_CHARS} characters"
            )
        return _found(chat_service.rename_chat(chat_id, title))

    @router.post("/{chat_id}/messages")
    def send_message(chat_id: str, body: ChatMessageBody):
        message = _message(body.message)
        return _replying(lambda: chat_service.reply(chat_id, message))

    @router.post(
        "/{chat_id}/confirmations/{confirmation_id}",
        status_code=status.HTTP_204_NO_CONTENT,
    )
    def confirm(chat_id: str, confirmation_id: str, body: ConfirmationBody):
        if not chat_service.confirm(chat_id, confirmation_id, body.confirmed):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Confirmation not found")
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.post("/bulk-delete")
    def delete_chats(body: BulkDeleteChatBody):
        """Ignores missing ones. kept is always empty, since deleting stops a reply in
        progress; tasks' bulk delete keeps running ones, and the UI reads both alike."""
        if not 1 <= len(body.ids) <= 100:
            raise ValidationFailed("ids must have between 1 and 100 items")
        for chat_id in dict.fromkeys(body.ids):
            chat_service.delete_chat(chat_id)
        return {"kept": []}

    @router.delete("/{chat_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_chat(chat_id: str):
        if not chat_service.delete_chat(chat_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Chat not found")
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return router
