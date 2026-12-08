from fastapi import APIRouter

from ....version import VERSION


def create_health_router() -> APIRouter:
    router = APIRouter()

    # Only says that it's running, so it doesn't need the token
    @router.get("/healthz")
    def healthz():
        return {"status": "success", "version": VERSION}

    return router
