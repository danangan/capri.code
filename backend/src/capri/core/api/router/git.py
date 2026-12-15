from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from ...git.github import GitHubHelper, GitHubUnavailableError

RepoName = Annotated[
    str, Field(pattern=r"^[\w.-]+/[\w.-]+$", description="GitHub repo as owner/name")
]


class RepositoryPublic(BaseModel):
    full_name: str
    default_branch: str


def create_repository_router(git_client: GitHubHelper) -> APIRouter:
    router = APIRouter(prefix="/repos")

    @router.get("", response_model=list[RepositoryPublic])
    def list_repositories():
        try:
            return git_client.list_repositories()
        except GitHubUnavailableError as e:
            raise HTTPException(
                status.HTTP_502_BAD_GATEWAY, f"Could not list repositories: {e}"
            ) from e

    return router
