from collections.abc import Generator
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from ...skills import dto
from ...skills.dto import MAX_FILE_CHARS, MAX_FILES, SkillImportError, SkillName
from ...skills.service import SkillNotFoundError, SkillService


def _to_one_line(text: str) -> str:
    return " ".join(text.split())


class SkillUpdate(BaseModel):
    description: Annotated[
        str,
        # It's part of the system prompt's list of skills
        AfterValidator(_to_one_line),
        StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
    ] = Field(description="What it's for, and when to use it")
    content: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=100_000),
    ] = Field(description="The instructions, as Markdown")
    source: Annotated[str, Field(max_length=1000)] = Field(
        description="The file or URL it's from"
    )

    def to_dto(self) -> dto.SkillUpdate:
        return dto.SkillUpdate(
            description=self.description, content=self.content, source=self.source
        )


class SkillStatus(BaseModel):
    enabled: bool


class SourceFile(BaseModel):
    path: Annotated[str, Field(min_length=1, max_length=1000)]
    content: Annotated[str, Field(max_length=MAX_FILE_CHARS)]

    def to_dto(self) -> dto.SourceFile:
        return dto.SourceFile(path=self.path, content=self.content)


class ExtractFilesRequest(BaseModel):
    files: Annotated[list[SourceFile], Field(min_length=1, max_length=MAX_FILES)]


class ExtractGitHubRequest(BaseModel):
    url: Annotated[str, Field(max_length=1000)]


class SkillDraftPublic(BaseModel):
    """A skill that hasn't been saved."""

    name: str
    description: str
    content: str
    source: str


class SkillPublic(SkillDraftPublic):
    enabled: bool
    updated_at: str


class ExtractionResultPublic(BaseModel):
    skills: list[SkillDraftPublic]
    problems: list[str] = Field(description="Files that couldn't be used, and why")


@contextmanager
def _http_errors() -> Generator[None]:
    try:
        yield
    except SkillNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND) from None
    except SkillImportError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e)) from None


def create_skill_router(skill_service: SkillService) -> APIRouter:
    router = APIRouter(prefix="/skills")

    @router.get("", response_model=list[SkillPublic])
    def list_skills():
        return skill_service.list_skills()

    @router.post("/extract", response_model=ExtractionResultPublic)
    def extract_from_files(request: ExtractFilesRequest):
        with _http_errors():
            return skill_service.extract_from_files(
                [file.to_dto() for file in request.files]
            )

    @router.post("/extract-github", response_model=ExtractionResultPublic)
    def extract_from_github(request: ExtractGitHubRequest):
        with _http_errors():
            return skill_service.extract_from_github(request.url)

    @router.put("/{name}", status_code=status.HTTP_204_NO_CONTENT)
    def save_skill(name: SkillName, skill: SkillUpdate):
        skill_service.save(name, skill.to_dto())

    @router.put("/{name}/status", status_code=status.HTTP_204_NO_CONTENT)
    def update_status(name: SkillName, update: SkillStatus):
        with _http_errors():
            skill_service.set_enabled(name, update.enabled)

    @router.delete("/{name}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_skill(name: SkillName):
        with _http_errors():
            skill_service.delete(name)

    return router
