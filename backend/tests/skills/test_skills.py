import shutil
import time

import pytest

from capri.core.agent.tools.skills import skill_tool_bindings
from capri.core.skills.dto import FolderNotFoundError, InvalidFolderError, Skill
from capri.core.skills.frontmatter import parse_front_matter
from capri.core.skills.scanner import SKILL_FILE_NAME
from capri.core.skills.service import SkillService
from capri.core.skills.store import SkillStore
from capri.core.skills.tool import MAX_MATCHES, SkillTools


def write_skill(directory, front_matter, body=""):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / SKILL_FILE_NAME
    path.write_text(f"---\n{front_matter}\n---\n{body}")
    return path


def write_file(path, content: str | bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content)


@pytest.fixture
def service(tmp_path):
    return SkillService(SkillStore(tmp_path / "skills.db"))


@pytest.fixture
def folder(tmp_path):
    path = tmp_path / "folder"
    path.mkdir()
    return path


def skill(name, location, description=""):
    return Skill(name=name, description=description, location=str(location), folder="")


@pytest.fixture
def test_skills(tmp_path):
    return [
        skill(
            "review-code",
            write_skill(
                tmp_path / "review", "name: review-code", "# Review\n\nLook closely."
            ),
            "Use it to review a change",
        ),
        skill(
            "release-notes",
            write_skill(
                tmp_path / "notes", "name: release-notes", "# Notes\n\nBe brief."
            ),
            "Write the notes for a release",
        ),
    ]


def listed_names(text):
    return ",".join(
        line[2:].split(":", 1)[0] for line in text.splitlines() if line.startswith("- ")
    )


def test_parse_front_matter():
    assert parse_front_matter(
        '﻿---\r\nname: "my skill"\r\ndescription: >\r\n  Folded\r\n  over lines'
        "\r\nother: 'it''s'\r\n---\r\n# Body"
    ) == (
        {"name": "my skill", "description": "Folded over lines", "other": "it's"},
        "# Body",
    )
    assert parse_front_matter("# No front matter") is None
    assert parse_front_matter("---\nname: unclosed") is None


def test_add_folder_indexes_its_skills(service, folder):
    write_skill(
        folder / "review", "name: review-code\ndescription: Review a change", "# Review"
    )
    # Named after its folder
    write_skill(folder / "nested" / "Release Notes", "description: Write release notes")
    write_skill(folder / "broken", "name: broken", "No description")
    write_skill(folder / "copy", "name: review-code\ndescription: Another", "# Copy")
    write_skill(folder / "node_modules" / "dep", "name: dep\ndescription: Skipped")
    write_skill(folder / ".hidden", "name: hidden\ndescription: Skipped")

    result = service.add_folder(str(folder))
    assert result.folder.skill_count == 2
    assert len(result.problems) == 2
    release, review = service.list_skills()
    assert (release.name, review.name) == ("release-notes", "review-code")
    assert review.folder == str(folder)
    # copy comes before review, so it keeps the name
    assert review.location == str(folder / "copy" / SKILL_FILE_NAME)

    with pytest.raises(InvalidFolderError, match="full path"):
        service.add_folder("relative/path")
    with pytest.raises(InvalidFolderError, match="can't be opened"):
        service.add_folder(str(folder / "missing"))
    with pytest.raises(InvalidFolderError, match="a file, not a folder"):
        service.add_folder(str(folder / "review" / SKILL_FILE_NAME))


def test_the_first_folder_keeps_a_shared_name(service, tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    write_skill(first, "name: shared\ndescription: First")
    write_skill(second, "name: shared\ndescription: Second")
    service.add_folder(str(first))
    result = service.add_folder(str(second))
    assert result.folder.skill_count == 0
    [problem] = result.problems
    assert "already the name" in problem

    results = service.rescan()
    assert [r.folder.skill_count for r in results] == [1, 0]
    [kept] = service.list_skills()
    assert kept.description == "First"


def test_rescan_and_remove(service, folder):
    service.add_folder(str(folder))
    write_skill(folder / "new", "name: new-one\ndescription: Added later")
    assert service.rescan()[0].folder.skill_count == 1

    # A folder that's gone keeps its place, with no skills
    shutil.rmtree(folder)
    [result] = service.rescan()
    assert result.folder.skill_count == 0
    assert len(result.problems) == 1

    service.remove_folder(str(folder))
    assert service.list_folders() == []
    with pytest.raises(FolderNotFoundError):
        service.remove_folder(str(folder))


def test_rescan_records_when_each_skill_was_last_seen(service, folder):
    write_skill(folder / "review", "name: review-code\ndescription: Review a change")
    service.add_folder(str(folder))
    [before] = service.list_skills()
    assert before.last_seen_at
    time.sleep(0.002)
    service.rescan()
    [after] = service.list_skills()
    assert after.last_seen_at > before.last_seen_at


def test_a_left_out_file_stays_on_its_folder(service, folder):
    """So the page shows it after the scan that found it, not only in that scan's
    answer."""
    write_skill(folder / "broken", "name: broken", "No description")
    service.add_folder(str(folder))
    [saved] = service.list_folders()
    [problem] = saved.problems
    assert "front matter" in problem

    # Once the file has its description, a rescan picks it up and the warning goes
    write_skill(folder / "broken", "name: broken\ndescription: Now it works")
    service.rescan()
    [saved] = service.list_folders()
    assert (saved.problems, saved.skill_count) == ([], 1)


@pytest.mark.parametrize(
    ("search", "names"),
    [
        ("review", "review-code"),
        ("a \"'", ""),
        ("RELEASE", "release-notes"),
        ("notes", "release-notes"),
        ("", "review-code,release-notes"),
        ("it", "review-code,release-notes"),
        ("review release", ""),
        ("code change", "review-code"),
    ],
)
def test_find_skills_matches_name_and_description(test_skills, search, names):
    found = SkillTools(test_skills).find(search)
    assert listed_names(found) == names
    if not names:
        assert "No skills match" in found


def test_list_all_skills(test_skills):
    assert (
        listed_names(SkillTools(test_skills).list_all()) == "review-code,release-notes"
    )
    assert "no skills" in SkillTools([]).list_all()


def test_lists_are_limited():
    skills = [
        Skill(
            name="skill-" + "x" * (i + 1),
            description="Same description",
            location="",
            folder="",
        )
        for i in range(MAX_MATCHES + 2)
    ]
    tools = SkillTools(skills)
    for listed in [tools.find("same"), tools.list_all()]:
        assert listed.count("\n- ") + 1 == MAX_MATCHES
        assert "2 more" in listed


def test_load_skills_reads_the_file_without_its_front_matter(test_skills, tmp_path):
    tools = SkillTools(test_skills, 1000)
    loaded = tools.load("review-code")
    assert "Skill: review-code" in loaded
    assert "Look closely." in loaded
    assert "name:" not in loaded
    assert "there's no skill called missing" in tools.load("missing")
    # It reads the file when called, so an edit shows without indexing again
    write_skill(tmp_path / "review", "name: review-code", "Changed.")
    assert "Changed." in tools.load("review-code")
    (tmp_path / "review" / SKILL_FILE_NAME).unlink()
    assert "no longer exists" in tools.load("review-code")


def test_load_skills_returns_every_part(tmp_path):
    content = "aé" * 10
    location = write_skill(tmp_path, "name: long", content)
    tools = SkillTools([skill("long", location)], 4)
    parts = []
    for part in range(1, 6):
        loaded = tools.load("long", "", part)
        assert "part " in loaded
        parts.append(loaded.split("\n\n", 1)[1])
    assert "".join(parts) == content
    for part in (0, 6):
        assert "parts 1 to 5" in tools.load("long", "", part)
    # A model with no context window set still gets the whole skill
    assert content in SkillTools([skill("long", location)]).load("long")


def test_load_skills_lists_and_reads_its_other_files(tmp_path):
    directory = tmp_path / "review"
    location = write_skill(
        directory, "name: review-code", "Read references/checklist.md first."
    )
    write_file(directory / "references" / "checklist.md", "- Tests pass")
    write_file(directory / "scripts" / "lint.sh", "#!/bin/sh\necho lint")
    write_file(directory / "logo.png", b"\x89PNG\x00\x01")
    write_file(directory / ".git" / "config", "secret")
    write_file(directory / "node_modules" / "dep" / "index.js", "")
    # A nested skill is a skill of its own, not one of this one's files
    write_skill(directory / "nested", "name: nested\ndescription: Nested")
    write_file(tmp_path / "outside.md", "Outside")
    (directory / "link.md").symlink_to(tmp_path / "outside.md")
    tools = SkillTools([skill("review-code", location)], 1000)

    loaded = tools.load("review-code")
    for wanted in [
        "Read references/checklist.md first.",
        "- references/checklist.md (12 B)",
        "- scripts/lint.sh",
        "- logo.png",
    ]:
        assert wanted in loaded
    for unwanted in [".git", "node_modules", "nested", "SKILL.md ("]:
        assert unwanted not in loaded

    loaded = tools.load("review-code", "references/checklist.md")
    assert "file references/checklist.md" in loaded
    assert "- Tests pass" in loaded
    assert "Other files" not in loaded
    for file, wanted in {
        "../outside.md": "inside the skill's folder",
        "/etc/hosts": "inside the skill's folder",
        "link.md": "outside the skill's folder",
        ".git/config": "hidden",
        "logo.png": "isn't a text file",
        "missing.md": "doesn't exist",
        "references": "isn't a file",
        "references/../../outside.md": "inside the skill's folder",
    }.items():
        loaded = tools.load("review-code", file)
        assert wanted in loaded, file
        assert "Outside" not in loaded
        assert "secret" not in loaded


def test_the_agent_gets_three_tools_with_their_arguments(test_skills):
    bindings = skill_tool_bindings(SkillTools(test_skills, 1000))
    tools = {t.name: t for t in bindings}
    assert set(tools) == {"list_all_skills", "find_skills", "load_skills"}
    assert set(tools["load_skills"].args) == {"skill_name", "file", "part"}
    assert "The skill's name" in str(tools["load_skills"].args["skill_name"])
    found = tools["find_skills"].run_fn(None, {"search": "review"})  # ty: ignore[invalid-argument-type]
    assert "review-code" in found
