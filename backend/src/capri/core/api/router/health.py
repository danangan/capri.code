from collections.abc import Callable

from fastapi import APIRouter

from ....version import get_version
from ...llm import Endpoint, LLMUnavailableError, gateway_ready


def create_health_router(get_endpoint: Callable[[], Endpoint]) -> APIRouter:
    """Only says what's running, so it doesn't need the token. The UI waits for
    llm_gateway too, as the gateway can start after the API."""
    router = APIRouter()

    @router.get("/healthz")
    def healthz():
        try:
            gateway = gateway_ready(get_endpoint(), timeout=1)
        except LLMUnavailableError:
            gateway = False
        return {"status": "success", "version": get_version(), "llm_gateway": gateway}

    return router
