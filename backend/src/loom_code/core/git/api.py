from typing import Protocol

from fastapi import APIRouter, HTTPException, status

from .github import GitHubUnavailableError
from .models import Repository


class RepositoryListerProtocol(Protocol):
    def list_repositories(self) -> list[Repository]: ...


def create_repository_router(repository_lister: RepositoryListerProtocol) -> APIRouter:
    router = APIRouter(prefix="/repos")

    @router.get("")
    def list_repositories() -> list[Repository]:
        try:
            return repository_lister.list_repositories()
        except GitHubUnavailableError as e:
            raise HTTPException(
                status.HTTP_502_BAD_GATEWAY, f"Could not list repositories: {e}"
            ) from e

    return router
