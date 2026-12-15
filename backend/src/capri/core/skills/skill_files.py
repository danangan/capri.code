"""The other files in a skill's folder, which load_skills lists and reads."""

import os
from dataclasses import dataclass
from pathlib import Path

from .scanner import SKILL_FILE_NAME, SKIPPED_DIRS

MAX_LISTED_FILES = 100
"""So a big folder can't fill the context window."""
MAX_SKILL_FILE_BYTES = 1 << 20
"""The largest file load_skills reads, other than SKILL.md."""


class SkillFileError(Exception):
    pass


@dataclass(frozen=True)
class SkillFile:
    path: str
    """Relative to the skill's folder, with slashes."""
    size: int


def list_skill_files(location: str) -> tuple[list[SkillFile], bool]:
    """The files next to a SKILL.md and in its subfolders, and whether there are more.
    Skips hidden and dependency folders, and subfolders that are skills of their own."""
    root = os.path.dirname(location)
    files: list[SkillFile] = []

    def walk(directory: str) -> bool:
        try:
            with os.scandir(directory) as scan:
                children = sorted(scan, key=lambda entry: entry.name)
        except OSError:
            return True
        for entry in children:
            name = entry.name
            if entry.is_dir(follow_symlinks=False):
                if name.startswith(".") or name in SKIPPED_DIRS:
                    continue
                if os.path.exists(os.path.join(entry.path, SKILL_FILE_NAME)):
                    continue
                if not walk(entry.path):
                    return False
                continue
            if entry.path == location or name.startswith("."):
                continue
            if not entry.is_file(follow_symlinks=False):
                continue
            if len(files) == MAX_LISTED_FILES:
                return False
            try:
                size = entry.stat(follow_symlinks=False).st_size
            except OSError:
                continue
            relative = os.path.relpath(entry.path, root).replace(os.sep, "/")
            files.append(SkillFile(path=relative, size=size))
        return True

    complete = walk(root)
    return files, not complete


def read_skill_file(location: str, relative: str) -> str:
    """A text file in the skill's folder. The path can't leave the folder, even through
    a symbolic link, or go into a hidden folder."""
    cleaned = os.path.normpath(relative.replace("/", os.sep)) if relative else ""
    if (
        not relative
        or os.path.isabs(cleaned)
        or cleaned in (".", "..")
        or cleaned.startswith(".." + os.sep)
    ):
        raise SkillFileError(
            "give a path inside the skill's folder, as load_skills lists it"
        )
    if any(segment.startswith(".") for segment in cleaned.split(os.sep)):
        raise SkillFileError("hidden files and folders can't be read")
    root = Path(location).parent.resolve(strict=True)
    try:
        target = (root / cleaned).resolve(strict=True)
    except FileNotFoundError as error:
        raise SkillFileError(f"{relative} doesn't exist") from error
    if not target.is_relative_to(root):
        raise SkillFileError("the path leads outside the skill's folder")
    if not target.is_file():
        raise SkillFileError(f"{relative} isn't a file")
    if target.stat().st_size > MAX_SKILL_FILE_BYTES:
        raise SkillFileError(f"{relative} is larger than {MAX_SKILL_FILE_BYTES} bytes")
    content = target.read_bytes()
    try:
        text = content.decode()
    except UnicodeDecodeError:
        text = None
    if text is None or "\x00" in text:
        raise SkillFileError(f"{relative} isn't a text file")
    return text


def format_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def describe_skill_files(location: str) -> str:
    """The list load_skills adds after a skill's instructions, or ""."""
    files, more = list_skill_files(location)
    if not files:
        return ""
    lines = [
        "Other files in this skill. Read one with load_skills and its path as file:"
    ]
    lines += [f"- {file.path} ({format_size(file.size)})" for file in files]
    if more:
        lines.append(
            f"There are more than {MAX_LISTED_FILES}. Only these can be listed, but the"
            " others can still be read by path."
        )
    return "\n".join(lines)
