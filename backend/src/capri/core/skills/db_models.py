from sqlalchemy.orm import Mapped, mapped_column

from ..db.orm import Base, JSONText


class SkillFolderRow(Base):
    __tablename__ = "skill_folders"

    path: Mapped[str] = mapped_column(primary_key=True)
    added_at: Mapped[str]
    problems: Mapped[list[str]] = mapped_column(JSONText, server_default="[]")
    """The files the last scan of this folder left out, and why."""


class SkillRow(Base):
    __tablename__ = "skills"

    name: Mapped[str] = mapped_column(primary_key=True)
    description: Mapped[str]
    location: Mapped[str]
    folder: Mapped[str]
    last_seen_at: Mapped[str] = mapped_column(server_default="")
    """When a scan last found the file."""
