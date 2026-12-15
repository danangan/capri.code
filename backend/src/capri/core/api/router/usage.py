from fastapi import APIRouter, Request

from ...usage import DAYS_7, MAX_DAYS, UsageService
from .common import ValidationFailed


def create_usage_router(usage_service: UsageService) -> APIRouter:
    """/usage: the tokens the runs and the chats used each day."""
    router = APIRouter()

    @router.get("/usage")
    def get_usage(request: Request):
        days = DAYS_7
        if raw := request.query_params.get("days"):
            try:
                days = int(raw)
            except ValueError:
                days = 0
            if not 1 <= days <= MAX_DAYS:
                raise ValidationFailed(f"days must be between 1 and {MAX_DAYS}")
        return usage_service.get(days).to_json()

    return router
