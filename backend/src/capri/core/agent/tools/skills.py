from typing import Any

from ...skills.tool import SkillTools
from ..binding import ToolBinding, binding, string_arg


def skill_tool_bindings(tools: SkillTools) -> list[ToolBinding]:
    """list_all_skills, find_skills and load_skills."""

    def load(_, args: dict[str, Any]) -> str:
        part = args.get("part", 1)
        part = (
            int(part)
            if isinstance(part, (int, float)) and not isinstance(part, bool)
            else 1
        )
        name = args.get("skill_name")
        return tools.load(
            "<nil>" if name is None else str(name), string_arg(args, "file"), part
        )

    return [
        binding("list_all_skills", lambda _, args: tools.list_all()),
        binding("find_skills", lambda _, args: tools.find(string_arg(args, "search"))),
        binding("load_skills", load),
    ]
