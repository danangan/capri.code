"""The agent's tools for the skills indexed when the agent was made: list_all_skills,
find_skills and load_skills. The system prompt doesn't list the skills, so these are
how it finds one. load_skills reads the file, so edits show without a rescan."""

from collections.abc import Sequence
from dataclasses import dataclass

from langchain.tools import BaseTool, tool

from .dto import Skill
from .scanner import read_instructions
from .skill_files import SkillFileError, describe_skill_files, read_skill_file

MAX_MATCHES = 50
"""How many skills list_all_skills and find_skills name at once, so a big folder can't
fill the context window."""
MAX_SKILL_BYTES = 1 << 20
"""The largest SKILL.md load_skills reads."""


@dataclass
class SkillTools:
    skills: Sequence[Skill]
    max_chars: int = 0
    """The most of a skill's instructions one load_skills call returns."""

    def list_all(self) -> str:
        if not self.skills:
            return "The user has no skills."
        return self._describe(self.skills, "")

    def find(self, search: str) -> str:
        """Each skill that has every word of `search` in its name or description."""
        words = search.lower().split()
        matches = [
            skill
            for skill in self.skills
            if all(
                word in f"{skill.name}\n{skill.description}".lower() for word in words
            )
        ]
        if not matches:
            return (
                f'No skills match "{search}". Try a different word, list them all with'
                " list_all_skills, or go on without a skill."
            )
        return self._describe(matches, "Search for a narrower word to see the rest.")

    def load(self, name: str, file: str = "", part: int = 1) -> str:
        """A skill's instructions, or one of the other files in its folder. The
        instructions' last part lists the other files."""
        skill = next((s for s in self.skills if s.name == name), None)
        if skill is None:
            names = ", ".join(s.name for s in self.skills)
            return f"Error: there's no skill called {name}. Skills: {names}"
        files = ""
        try:
            if file:
                content = read_skill_file(skill.location, file)
            else:
                content = read_instructions(skill.location, MAX_SKILL_BYTES)
                files = describe_skill_files(skill.location)
        except (OSError, SkillFileError) as error:
            return f"Error: {name} can't be read: {error}"
        # A model with no context window set still gets one part, not no reply
        max_chars = self.max_chars if self.max_chars > 0 else len(content) + 1
        parts = [
            content[i : i + max_chars] for i in range(0, len(content), max_chars)
        ] or [""]
        if not 1 <= part <= len(parts):
            return f"Error: {name} has parts 1 to {len(parts)}"
        label = f" (part {part} of {len(parts)})" if len(parts) > 1 else ""
        header = (
            f"Skill: {name}, file {file}{label}" if file else f"Skill: {name}{label}"
        )
        text = f"{header}\n\n{parts[part - 1]}"
        if files and part == len(parts):
            text += f"\n\n---\n{files}"
        return text

    def _describe(self, skills: Sequence[Skill], narrower: str) -> str:
        text = "\n".join(f"- {s.name}: {s.description}" for s in skills[:MAX_MATCHES])
        if (more := len(skills) - MAX_MATCHES) > 0:
            narrower = narrower or "Use find_skills to see the rest."
            text += f"\n\nThere are {more} more. {narrower}"
        return text


def create_skill_tools(skills: Sequence[Skill], max_chars: int) -> list[BaseTool]:
    skill_tools = SkillTools(skills, max_chars)

    @tool(parse_docstring=True)
    def list_all_skills() -> str:
        """List the user's skills, which are instructions for certain kinds of work, with their descriptions. Use find_skills instead when you know what kind of work you need one for."""
        return skill_tools.list_all()

    @tool(parse_docstring=True)
    def find_skills(search: str) -> str:
        """Search the user's skills by their names and descriptions. Search before you start, and get a fitting one with load_skills before you follow it.

        Args:
            search: The words to look for, such as 'review' or 'release notes'. A skill matches if it has all of them
        """
        return skill_tools.find(search)

    @tool(parse_docstring=True)
    def load_skills(skill_name: str, file: str = "", part: int = 1) -> str:
        """Get one of the user's skills, from list_all_skills or find_skills, as its instructions, with a list of the other files in its folder. Long ones have several parts: get all of them before you start. To read one of its other files, such as a reference the instructions mention, give its path as file. These files are on the user's computer, not in your sandbox, so you can read them but not run them.

        Args:
            skill_name: The skill's name
            file: One of the skill's other files, by the path load_skills listed. Leave it out for the instructions
            part: Which part, starting at 1
        """
        return skill_tools.load(skill_name, file, part)

    return [list_all_skills, find_skills, load_skills]
