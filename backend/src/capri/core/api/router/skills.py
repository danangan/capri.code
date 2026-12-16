from collections.abc import Generator
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel

from ...skills.dto import (
    FolderNotFoundError,
    InvalidFolderError,
    ScanResult,
    Skill,
    SkillFolder,
)
from ...skills.service import SkillService

MAX_FOLDER_PATH = 4096
PATH_LENGTH = f"path must be between 1 and {MAX_FOLDER_PATH} characters"


class SkillFolderBody(BaseModel):
    path: str = ""


@contextmanager
def _http_errors() -> Generator[None]:
    try:
        yield
    except FolderNotFoundError:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "Skill folder not found"
        ) from None
    except InvalidFolderError as e:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, [{"msg": str(e)}]
        ) from None


def _check_path(path: str):
    if not path or len(path) > MAX_FOLDER_PATH:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, [{"msg": PATH_LENGTH}]
        )


def create_skill_router(skill_service: SkillService) -> APIRouter:
    """A folder's path is in the query or body, since it has slashes."""
    router = APIRouter()

    @router.get("/skills", response_model=list[Skill])
    def list_skills():
        return skill_service.list_skills()

    @router.get("/skill-folders", response_model=list[SkillFolder])
    def list_folders():
        return skill_service.list_folders()

    @router.post("/skill-folders", response_model=ScanResult)
    def add_folder(body: SkillFolderBody):
        _check_path(body.path)
        with _http_errors():
            return skill_service.add_folder(body.path)

    @router.delete("/skill-folders", status_code=status.HTTP_204_NO_CONTENT)
    def remove_folder(path: Annotated[str, Query()] = ""):
        _check_path(path)
        with _http_errors():
            skill_service.remove_folder(path)

    @router.post("/skill-folders/rescan", response_model=list[ScanResult])
    def rescan():
        return skill_service.rescan()

    return router
