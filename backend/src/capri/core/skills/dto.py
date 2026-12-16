"""A skill is a SKILL.md file, in a folder the user picks, whose front matter has its
name and description."""

from pydantic import BaseModel


class Skill(BaseModel):
    name: str
    description: str
    location: str
    """The SKILL.md file's absolute path."""
    folder: str
    """The folder it was found in."""
    last_seen_at: str = ""
    """When a scan last found the file."""


class SkillFolder(BaseModel):
    path: str
    added_at: str
    skill_count: int
    problems: list[str]
    """The files the last scan of this folder left out, and why."""


class ScanResult(BaseModel):
    """A folder after indexing it, with the files that couldn't be used."""

    folder: SkillFolder
    problems: list[str]


class FolderNotFoundError(Exception):
    pass


class InvalidFolderError(Exception):
    pass
