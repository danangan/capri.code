"""Reads text files from public GitHub repositories. They're only kept in memory."""

import io
import re
import tarfile
from pathlib import PurePosixPath
from typing import NamedTuple
from urllib.parse import quote, unquote, urlsplit

import requests

from .dto import MAX_FILE_CHARS, MAX_FILES, SkillImportError, SourceFile

# Doesn't need an account, and gets every file with one request
ARCHIVE_URL = "https://codeload.github.com/{owner}/{repo}/tar.gz/{ref}"
TIMEOUT_SECONDS = 60
MAX_DOWNLOAD_BYTES = 50_000_000
MAX_UNPACKED_BYTES = 500_000_000
MAX_ENTRIES = 50_000
TEXT_SUFFIXES = {".md", ".mdc", ".markdown", ".txt"}


class GitHubSource(NamedTuple):
    owner: str
    repo: str
    ref: str
    path: PurePosixPath
    is_file: bool

    def url(self, path: str) -> str:
        repo = f"https://github.com/{self.owner}/{self.repo}"
        return f"{repo}/blob/{quote(self.ref)}/{quote(path)}"


def parse_url(url: str) -> GitHubSource:
    """Branches with a slash in their name aren't supported, since the URL doesn't show
    where the name ends."""
    error = SkillImportError(
        "Enter the URL of a public GitHub repository, or of a folder or file in it, such"
        " as https://github.com/owner/repo/tree/main/skills"
    )
    try:
        parsed = urlsplit(url.strip())
        host, port = parsed.hostname, parsed.port
    except ValueError as e:
        raise error from e
    if (
        parsed.scheme != "https"
        or host not in ("github.com", "www.github.com")
        or port is not None
        or parsed.username is not None
    ):
        raise error
    parts = [unquote(part) for part in parsed.path.split("/") if part]
    if any(part in (".", "..") or "/" in part or "\\" in part for part in parts):
        raise error
    match parts:
        case [owner, repo]:
            kind, ref, path = "tree", "HEAD", []
        case [owner, repo, "tree" | "blob" as kind, ref, *path]:
            pass
        case _:
            raise error
    repo = repo.removesuffix(".git")
    if (
        not all(re.fullmatch(r"[\w.-]+", part, re.ASCII) for part in (owner, repo, ref))
        or repo in ("", ".", "..")
        or (kind == "blob" and not path)
    ):
        raise error
    return GitHubSource(owner, repo, ref, PurePosixPath(*path), kind == "blob")


class _LimitedReader(io.RawIOBase):
    """The compressed size can be missing from the response, or wrong."""

    def __init__(self, stream):
        super().__init__()
        self._stream = stream
        self._left = MAX_DOWNLOAD_BYTES

    def read(self, size: int = -1, /) -> bytes:
        data = self._stream.read(size)
        self._left -= len(data)
        if self._left < 0:
            raise SkillImportError("The repository is too large to download")
        return data


def _is_wanted(path: PurePosixPath, source: GitHubSource) -> bool:
    if source.is_file:
        return path == source.path
    return path.is_relative_to(source.path) and path.suffix.lower() in TEXT_SUFFIXES


def _is_skill(path: str) -> bool:
    return PurePosixPath(path).name.lower() == "skill.md"


def _read_archive(
    stream, source: GitHubSource
) -> tuple[dict[str, str], dict[str, str]]:
    """Returns each file's text, and why any others couldn't be read."""
    files: dict[str, str] = {}
    problems: dict[str, str] = {}
    unpacked = 0
    # `|` reads it in order, without needing the whole file
    with tarfile.open(None, "r|gz", _LimitedReader(stream)) as archive:
        for entries, member in enumerate(archive, 1):
            unpacked += member.size
            if unpacked > MAX_UNPACKED_BYTES or entries > MAX_ENTRIES:
                raise SkillImportError("The repository is too large")
            # Without the folder that GitHub puts everything in
            path = PurePosixPath(*PurePosixPath(member.name).parts[1:])
            # Not links, which could lead to other files
            if not member.isreg() or not _is_wanted(path, source):
                continue
            if member.size > MAX_FILE_CHARS:
                problems[str(path)] = "it's too large"
                continue
            data = archive.extractfile(member)
            assert data
            try:
                files[str(path)] = data.read().decode()
            except UnicodeDecodeError:
                problems[str(path)] = "it isn't text"
    return files, problems


def fetch_files(url: str) -> tuple[list[SourceFile], list[str]]:
    """Returns the SKILL.md files, or all text files if there aren't any, and why any
    others couldn't be read. Their paths are URLs."""
    source = parse_url(url)
    archive_url = ARCHIVE_URL.format(
        owner=source.owner, repo=source.repo, ref=source.ref
    )
    try:
        with requests.get(
            archive_url, stream=True, timeout=TIMEOUT_SECONDS, allow_redirects=False
        ) as response:
            if response.status_code == 404:
                raise SkillImportError(
                    "GitHub couldn't find it. Check the URL, and that the repository is"
                    " public. Branches with a slash in their name aren't supported."
                )
            if response.status_code != 200:
                raise SkillImportError(
                    f"GitHub returned an error ({response.status_code})"
                )
            files, problems = _read_archive(response.raw, source)
    except requests.RequestException as e:
        raise SkillImportError(f"Could not reach GitHub ({type(e).__name__})") from e
    # urllib3's errors can also be raised while reading
    except (tarfile.TarError, EOFError, OSError, ValueError) as e:
        raise SkillImportError("Could not read the files from GitHub") from e

    if any(_is_skill(path) for path in (*files, *problems)):
        files = {path: text for path, text in files.items() if _is_skill(path)}
        problems = {path: why for path, why in problems.items() if _is_skill(path)}
    if not files and not problems:
        raise SkillImportError("There are no Markdown or text files there")
    if len(files) > MAX_FILES:
        raise SkillImportError(
            f"There are {len(files)} files, but the limit is {MAX_FILES}. Use the URL of"
            " a folder with fewer."
        )
    return (
        [SourceFile(path=source.url(p), content=text) for p, text in files.items()],
        [f"{path}: {why}" for path, why in problems.items()],
    )
