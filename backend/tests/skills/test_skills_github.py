import io
import tarfile

import pytest
import requests

from loom_code.core.skills import github
from loom_code.core.skills.dto import SkillImportError
from loom_code.core.skills.github import fetch_files, parse_url

REPO = "https://github.com/owner/repo"


def create_archive(files, links=()):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for path, content in files.items():
            data = content if isinstance(content, bytes) else content.encode()
            member = tarfile.TarInfo(f"repo-HEAD/{path}")
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
        for path in links:
            member = tarfile.TarInfo(f"repo-HEAD/{path}")
            member.type, member.linkname = tarfile.SYMTYPE, "/etc/passwd"
            archive.addfile(member)
    return buffer.getvalue()


@pytest.fixture
def respond(monkeypatch):
    requested = []

    def respond(data=b"", status=200, error=None):
        class Response:
            status_code = status
            raw = io.BytesIO(data)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

        def get(url, **kwargs):
            assert kwargs["allow_redirects"] is False
            assert kwargs["timeout"]
            assert "headers" not in kwargs and "auth" not in kwargs
            requested.append(url)
            if error:
                raise error
            return Response()

        monkeypatch.setattr(requests, "get", get)
        return requested

    return respond


def paths(url=REPO):
    files, _ = fetch_files(url)
    return [f.path.removeprefix(f"{REPO}/blob/") for f in files]


@pytest.mark.parametrize(
    ("url", "ref", "path", "is_file"),
    [
        (REPO, "HEAD", ".", False),
        (f" {REPO}.git/ ", "HEAD", ".", False),
        (f"{REPO}/tree/v1.0", "v1.0", ".", False),
        (f"{REPO}/tree/main/a/my%20skills?tab=x#y", "main", "a/my skills", False),
        (f"{REPO}/blob/main/a/SKILL.md", "main", "a/SKILL.md", True),
    ],
)
def test_supported_urls(url, ref, path, is_file):
    source = parse_url(url)
    assert (source.owner, source.repo) == ("owner", "repo")
    assert (source.ref, str(source.path), source.is_file) == (ref, path, is_file)


@pytest.mark.parametrize(
    "url",
    [
        "",
        "owner/repo",
        "http://github.com/owner/repo",
        "https://github.com",
        "https://github.com/owner",
        "https://github.com.example.com/owner/repo",
        "https://example.com/owner/repo",
        "https://user@github.com/owner/repo",
        "https://github.com:8080/owner/repo",
        "https://github.com:bad/owner/repo",
        "https://[broken",
        "file:///etc/passwd",
        f"{REPO}/issues/1",
        f"{REPO}/tree",
        f"{REPO}/blob/main",
        f"{REPO}/tree/main/../other",
        f"{REPO}/tree/..%2F..%2Fother/x",
        f"{REPO}/tree/main%3Fx/y",
        "https://github.com/../repo",
        "https://github.com/owner/.git",
    ],
)
def test_other_urls_are_never_requested(url, respond):
    requested = respond()
    with pytest.raises(SkillImportError, match="Enter the URL of a public GitHub"):
        fetch_files(url)
    assert requested == []


def test_prefers_skill_files(respond):
    files = {"README.md": "Hi", "a/SKILL.md": "A", "b/skill.md": "B", "a/run.sh": "x"}
    requested = respond(create_archive(files))
    assert paths() == ["HEAD/a/SKILL.md", "HEAD/b/skill.md"]
    assert requested == ["https://codeload.github.com/owner/repo/tar.gz/HEAD"]


def test_uses_all_text_files_if_there_are_no_skill_files(respond):
    files = {"README.md": "Hi", "a/b.txt": "B", "c.mdc": "C", "run.py": "x"}
    respond(create_archive(files))
    assert paths() == ["HEAD/README.md", "HEAD/a/b.txt", "HEAD/c.mdc"]


def test_only_reads_the_folder_or_file_in_the_url(respond):
    files = {"a/SKILL.md": "A", "ab/SKILL.md": "AB", "SKILL.md": "Root", "x.py": "X"}
    respond(create_archive(files))
    assert paths(f"{REPO}/tree/main/a") == ["main/a/SKILL.md"]
    respond(create_archive(files))
    assert paths(f"{REPO}/blob/main/x.py") == ["main/x.py"]
    respond(create_archive(files))
    with pytest.raises(SkillImportError, match="no Markdown or text files"):
        fetch_files(f"{REPO}/tree/main/missing")


def test_skips_links_and_reports_unreadable_files(respond):
    files = {"a.md": "A", "binary.md": b"\xff\xfe", "big.md": "x" * 200_001}
    respond(create_archive(files, links=["link.md"]))
    found, problems = fetch_files(REPO)
    assert [(f.path, f.content) for f in found] == [(f"{REPO}/blob/HEAD/a.md", "A")]
    assert problems == ["binary.md: it isn't text", "big.md: it's too large"]


def test_only_reports_problems_with_files_it_would_use(respond):
    files = {"a/SKILL.md": "A", "b/SKILL.md": b"\xff", "data.txt": b"\xff"}
    respond(create_archive(files))
    found, problems = fetch_files(REPO)
    assert [f.content for f in found] == ["A"]
    assert problems == ["b/SKILL.md: it isn't text"]

    # It doesn't use other files instead
    respond(create_archive({"SKILL.md": b"\xff", "README.md": "Hi"}))
    assert fetch_files(REPO) == ([], ["SKILL.md: it isn't text"])


@pytest.mark.parametrize(
    ("limit", "value"),
    [("MAX_DOWNLOAD_BYTES", 50), ("MAX_UNPACKED_BYTES", 5_000), ("MAX_ENTRIES", 1)],
)
def test_size_is_limited(respond, monkeypatch, limit, value):
    respond(create_archive({"a.bin": "0" * 10_000, "b.md": "B"}))
    monkeypatch.setattr(github, limit, value)
    with pytest.raises(SkillImportError, match="too large"):
        fetch_files(REPO)


def test_number_of_files_is_limited(respond):
    respond(create_archive({f"{i}/SKILL.md": "x" for i in range(101)}))
    with pytest.raises(SkillImportError, match="101 files, but the limit is 100"):
        fetch_files(REPO)


def test_errors(respond):
    for status, message in ((404, "repository is public"), (302, "302"), (500, "500")):
        respond(status=status)
        with pytest.raises(SkillImportError, match=message):
            fetch_files(REPO)
    respond(error=requests.ConnectTimeout("details"))
    with pytest.raises(SkillImportError, match=r"reach GitHub \(ConnectTimeout\)$"):
        fetch_files(REPO)
    for data in (b"", b"not an archive", create_archive({"a.md": "A" * 5_000})[:60]):
        respond(data)
        with pytest.raises(SkillImportError, match="Could not read"):
            fetch_files(REPO)
