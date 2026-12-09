from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

MAX_FILES = 100
MAX_FILE_CHARS = 200_000

SkillName = Annotated[
    str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=64)
]


def _to_one_line(text: str) -> str:
    return " ".join(text.split())


class SkillContent(BaseModel):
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


class SkillUpdate(SkillContent):
    source: Annotated[str, Field(max_length=1000)] = Field(
        description="The file or URL it's from"
    )


class SkillDraft(SkillUpdate):
    """A skill that hasn't been saved."""

    name: SkillName


class Skill(SkillDraft):
    enabled: bool
    updated_at: str


class SourceFile(BaseModel):
    path: Annotated[str, Field(min_length=1, max_length=1000)]
    content: Annotated[str, Field(max_length=MAX_FILE_CHARS)]


class ExtractionResult(BaseModel):
    skills: list[SkillDraft]
    problems: list[str] = Field(description="Files that couldn't be used, and why")


class SkillImportError(Exception):
    pass
