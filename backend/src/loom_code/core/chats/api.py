import json
from collections.abc import Iterator
from typing import Protocol

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import StreamingResponse

from ..api.bulk_delete import BulkDeleteRequest, BulkDeleteResult, bulk_delete
from .models import ChatMessageRequest, ChatRequest, ChatTitleRequest
from .service import ChatBusyError, ChatNotFoundError


class ChatServiceProtocol(Protocol):
    def create_chat(self, request: ChatRequest) -> Iterator[dict]: ...

    def reply(self, chat_id: str, message: str) -> Iterator[dict]: ...

    def list_chats(
        self, limit: int, offset: int, search: str, has_repo: bool | None
    ) -> dict: ...

    def get_chat(self, chat_id: str) -> dict | None: ...

    def update_model(self, chat_id: str, model: str) -> dict | None: ...

    def rename_chat(self, chat_id: str, title: str) -> dict | None: ...

    def delete_chat(self, chat_id: str) -> bool: ...


def _found(chat: dict | None) -> dict:
    if chat is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chat not found")
    return chat


def _busy() -> HTTPException:
    return HTTPException(
        status.HTTP_409_CONFLICT, "Wait for the current reply to finish"
    )


def _stream(chunks: Iterator[dict]) -> StreamingResponse:
    """In OpenAI's format: server-sent events with the chunks, then [DONE]"""

    def events():
        for chunk in chunks:
            yield f"data: {json.dumps(chunk)}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )


def create_chat_router(chat_service: ChatServiceProtocol) -> APIRouter:
    """Replies stream as OpenAI chat.completion.chunk server-sent events, see
    ChatService.reply. Closing the connection stops the reply."""
    router = APIRouter(prefix="/chats")

    @router.post("")
    def create_chat(request: ChatRequest):
        return _stream(chat_service.create_chat(request))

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

    def delete_or_false(chat_id: str) -> bool:
        try:
            return chat_service.delete_chat(chat_id)
        except ChatBusyError:
            return False

    @router.post("/bulk-delete")
    def delete_chats(request: BulkDeleteRequest) -> BulkDeleteResult:
        return bulk_delete(
            request.ids,
            delete_or_false,
            lambda chat_id: chat_service.get_chat(chat_id) is not None,
        )

    @router.delete("/{chat_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_chat(chat_id: str):
        try:
            found = chat_service.delete_chat(chat_id)
        except ChatBusyError as e:
            raise _busy() from e
        if not found:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Chat not found")

    return router
