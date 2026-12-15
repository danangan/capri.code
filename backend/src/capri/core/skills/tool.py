from collections.abc import Sequence

from langchain.tools import BaseTool, tool

from .dto import Skill


def create_skill_tool(skills: Sequence[Skill], max_chars: int) -> BaseTool:
    by_name = {skill.name: skill for skill in skills}

    @tool
    def use_skill(name: str, part: int = 1) -> str:
        """Get a skill's instructions. Long ones have several parts: get all of them before you start."""
        skill = by_name.get(name)
        if skill is None:
            return (
                f"Error: there's no skill called {name}. Skills: {', '.join(by_name)}"
            )
        content = skill.content
        parts = [content[i : i + max_chars] for i in range(0, len(content), max_chars)]
        if not 1 <= part <= len(parts):
            return f"Error: {name} has parts 1 to {len(parts)}"
        label = f" (part {part} of {len(parts)})" if len(parts) > 1 else ""
        return f"Skill: {name}{label}\n\n{parts[part - 1]}"

    return use_skill
