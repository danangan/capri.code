import logging

from fastapi import APIRouter

from ...chats.service import ChatService
from ...tasks.service import TaskService

logger = logging.getLogger(__name__)


def create_status_router(
    chat_service: ChatService | None, task_service: TaskService | None
) -> APIRouter:
    """Whether a chat is replying or a task is running, for the app's quit warning."""
    router = APIRouter(tags=["status"])

    @router.get("/status")
    def get_status():
        running = chat_service is not None and chat_service.has_active_reply()
        if not running and task_service is not None:
            try:
                running = task_service.has_active_run()
            except Exception:
                logger.warning("Could not check for active runs", exc_info=True)
        return {"running": running}

    return router
