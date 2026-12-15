import os
import re
from pathlib import Path

from .dto import Skill
from .frontmatter import parse_front_matter

SKILL_FILE_NAME = "SKILL.md"
# A folder such as the home folder would take long to walk, so the walk stops here
MAX_SCAN_ENTRIES = 20_000
MAX_SCAN_DEPTH = 6
# Only the front matter is read when indexing
MAX_FRONT_MATTER_BYTES = 64 * 1024
MAX_DESCRIPTION_CHARS = 1024

SKIPPED_DIRS = {"node_modules", "vendor", "target", "dist", "build"}
"""Folders that hold dependencies or build output, not skills."""

_NON_NAME = re.compile(r"[^a-z0-9]+")


def to_name(text: str) -> str:
    name = _NON_NAME.sub("-", text.lower()).strip("-")
    return name[:64].strip("-") if len(name) > 64 else name


def scan_folder(folder: str) -> tuple[list[Skill], list[str]]:
    """The SKILL.md files under `folder`, in lexical order, and the files left out. Of
    two with the same name, the first found is kept."""
    found: list[Skill] = []
    problems: list[str] = []
    seen: dict[str, str] = {}
    entries = 1  # The folder itself

    def walk(directory: str, depth: int) -> bool:
        """False once the walk has to stop."""
        nonlocal entries
        try:
            with os.scandir(directory) as scan:
                children = sorted(scan, key=lambda entry: entry.name)
        except OSError as error:
            problems.append(f"{directory}: {error.strerror or error}")
            return True
        for entry in children:
            entries += 1
            if entries > MAX_SCAN_ENTRIES:
                problems.append(
                    f"Stopped after {MAX_SCAN_ENTRIES} files: pick a folder with fewer files"
                )
                return False
            if entry.is_dir(follow_symlinks=False):
                name = entry.name
                if (
                    name.startswith(".")
                    or name in SKIPPED_DIRS
                    or depth + 1 > MAX_SCAN_DEPTH
                ):
                    continue
                if not walk(entry.path, depth + 1):
                    return False
                continue
            if entry.name.lower() != SKILL_FILE_NAME.lower():
                continue
            skill, problem = read_skill(entry.path)
            if skill is None:
                problems.append(f"{entry.path}: {problem}")
                continue
            skill.folder = folder
            if (other := seen.get(skill.name)) is not None:
                problems.append(
                    f"{entry.path}: {skill.name} is already the name of {other}"
                )
                continue
            seen[skill.name] = entry.path
            found.append(skill)
        return True

    walk(folder, 0)
    return found, problems


def read_skill(path: str) -> tuple[Skill | None, str]:
    """A SKILL.md's name and description, or why it can't be used. Without a name, it's
    named after its folder."""
    try:
        with open(path, "rb") as file:
            head = file.read(MAX_FRONT_MATTER_BYTES).decode(errors="replace")
    except OSError as error:
        return None, str(error)
    parsed = parse_front_matter(head)
    if parsed is None:
        return None, "it has no front matter with a name and description"
    fields, _ = parsed
    name = to_name(fields.get("name", "")) or to_name(Path(path).parent.name)
    if not name:
        return None, "it has no name"
    description = " ".join(fields.get("description", "").split())
    if not description:
        return None, "its front matter has no description"
    if len(description) > MAX_DESCRIPTION_CHARS:
        description = description[:MAX_DESCRIPTION_CHARS] + "…"
    return Skill(name=name, description=description, location=path, folder=""), ""


def read_instructions(location: str, max_bytes: int) -> str:
    """A skill's file without its front matter. Raises OSError with what went wrong."""
    path = Path(location)
    if not path.exists():
        raise OSError(f"{location} no longer exists")
    if path.stat().st_size > max_bytes:
        raise OSError(f"{location} is larger than {max_bytes} bytes")
    content = path.read_text(errors="replace")
    parsed = parse_front_matter(content)
    return (parsed[1] if parsed else content).strip()
