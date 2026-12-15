from datetime import UTC, datetime, timedelta
from typing import Protocol

from fastapi import APIRouter, Response, status
from pydantic import BaseModel

from ...db.orm import to_text
from .common import ValidationFailed


class PinnedStore(Protocol):
    def set_pinned_at(self, id: str, pinned_at: str, /) -> None: ...


class PinnedItem(BaseModel):
    kind: str = ""
    id: str = ""


class PinnedOrder(BaseModel):
    items: list[PinnedItem] = []


def create_pinned_router(chat_store: PinnedStore, task_store: PinnedStore) -> APIRouter:
    """Reorders the pinned chats and tasks, which share a section."""
    router = APIRouter(tags=["pinned"])
    stores = {"chat": chat_store, "task": task_store}

    @router.put("/pinned/order", status_code=status.HTTP_204_NO_CONTENT)
    def reorder(body: PinnedOrder):
        if not body.items:
            raise ValidationFailed("items must not be empty")
        base = datetime.now(UTC)
        # A second apart, so the order survives the text's precision
        for i, item in enumerate(body.items):
            if (store := stores.get(item.kind)) is None:
                raise ValidationFailed("kind must be chat or task")
            store.set_pinned_at(item.id, to_text(base + timedelta(seconds=i)))
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return router
