from enum import StrEnum
from typing import Annotated

from pydantic import (
    BaseModel,
    Field,
    StringConstraints,
    model_validator,
)

from ..git.models import RepoName

MAX_TITLE_CHARS = 80


class ChatMessageRequest(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ChatTitleRequest(BaseModel):
    title: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=MAX_TITLE_CHARS
        ),
    ]


class ChatRequest(ChatMessageRequest):
    repo: RepoName | None = None
    repos: list[RepoName] = Field(default_factory=list)
    base_branch: str = "main"
    model: str = Field(min_length=1)

    @model_validator(mode="after")
    def _sync_repos(self):
        if self.repos:
            self.repo = self.repos[0]
        elif self.repo:
            self.repos = [self.repo]
        return self


class ReplyStatus(StrEnum):
    SUCCESS = "success"
    FAILED = "failed"
