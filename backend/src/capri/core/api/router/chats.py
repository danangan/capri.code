import json
from collections.abc import Generator
from typing import Annotated

import anyio
from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, StringConstraints, model_validator
from starlette.concurrency import iterate_in_threadpool

from ...chats.dto import MAX_TITLE_CHARS, ChatRepos, NewChat
from ...chats.service import ChatBusyError, ChatNotFoundError, ChatService
from .git import RepoName


class ChatMessageRequest(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ChatTitleRequest(BaseModel):
    title: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=MAX_TITLE_CHARS
        ),
    ]


class ChatReposRequest(BaseModel):
    repos: list[RepoName] = Field(default_factory=list)
    base_branch: str = "main"

    def to_dto(self) -> ChatRepos:
        return ChatRepos(repos=self.repos, base_branch=self.base_branch)


class ChatRequest(ChatMessageRequest, ChatReposRequest):
    repo: RepoName | None = None
    model: str = Field(min_length=1)

    @model_validator(mode="after")
    def _sync_repos(self):
        if not self.repos and self.repo:
            self.repos = [self.repo]
        return self

    def to_dto(self) -> NewChat:
        return NewChat(
            message=self.message,
            repos=self.repos,
            base_branch=self.base_branch,
            model=self.model,
        )


class BulkDeleteChatRequest(BaseModel):
    ids: Annotated[list[str], Field(min_length=1, max_length=100)]


class BulkDeleteChatResult(BaseModel):
    kept: list[str] = Field(description="The ones that are replying")


def _found(chat: dict | None) -> dict:
    if chat is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chat not found")
    return chat


def _busy() -> HTTPException:
    return HTTPException(
        status.HTTP_409_CONFLICT, "Wait for the current reply to finish"
    )


def _stream(chunks: Generator[dict]) -> StreamingResponse:
    """In OpenAI's format: server-sent events with the chunks, then [DONE]"""

    async def events():
        try:
            async for chunk in iterate_in_threadpool(chunks):
                yield f"data: {json.dumps(chunk)}\n\n"
            yield "data: [DONE]\n\n"
        finally:
            # Also when the client disconnects, which stops the reply. Otherwise it's
            # closed when it's garbage collected, in any thread, which can be in the
            # middle of a transaction that saving the stopped reply then waits for.
            with anyio.CancelScope(shield=True):
                await anyio.to_thread.run_sync(chunks.close)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )


def create_chat_router(chat_service: ChatService) -> APIRouter:
    """Replies stream as OpenAI chat.completion.chunk server-sent events, see
    ChatService.reply. Closing the connection stops the reply."""
    router = APIRouter(prefix="/chats")

    @router.post("")
    def create_chat(request: ChatRequest):
        return _stream(chat_service.create_chat(request.to_dto()))

    @router.get("")
    def list_chats(
        limit: int = Query(10, ge=1, le=100),
        offset: int = Query(0, ge=0),
        search: str = Query("", max_length=200),
        has_repo: bool | None = None,
    ):
        return chat_service.list_chats(limit, offset, search.strip(), has_repo)

    @router.get("/{chat_id}")
    def get_chat(chat_id: str):
        return _found(chat_service.get_chat(chat_id))

    @router.patch("/{chat_id}/model")
    def update_chat_model(chat_id: str, model: str):
        return _found(chat_service.update_model(chat_id, model))

    @router.patch("/{chat_id}/repos")
    def update_chat_repos(chat_id: str, request: ChatReposRequest):
        return _found(chat_service.update_repos(chat_id, request.to_dto()))

    @router.patch("/{chat_id}/title")
    def rename_chat(chat_id: str, request: ChatTitleRequest):
        return _found(chat_service.rename_chat(chat_id, request.title))

    @router.post("/{chat_id}/messages")
    def send_message(chat_id: str, request: ChatMessageRequest):
        try:
            return _stream(chat_service.reply(chat_id, request.message))
        except ChatBusyError as e:
            raise _busy() from e
        except ChatNotFoundError as e:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Chat not found") from e

    @router.post("/bulk-delete")
    def delete_chats(request: BulkDeleteChatRequest) -> BulkDeleteChatResult:
        """Keeps replying chats without stopping the others, and ignores missing ones."""
        kept = []
        for chat_id in dict.fromkeys(request.ids):
            try:
                chat_service.delete_chat(chat_id)
            except ChatBusyError:
                kept.append(chat_id)
        return BulkDeleteChatResult(kept=kept)

    @router.delete("/{chat_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_chat(chat_id: str):
        try:
            found = chat_service.delete_chat(chat_id)
        except ChatBusyError as e:
            raise _busy() from e
        if not found:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Chat not found")

    return router
