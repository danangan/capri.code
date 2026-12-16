"""Tools as backend-go defines them: a name, description and JSON schema from
tools/definitions.json, and a function of the agent's context and the arguments the model
wrote. ToolRunMiddleware runs them."""

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from langchain.tools import BaseTool

from .context import AgentContext

DEFINITIONS: dict[str, dict] = {
    definition["name"]: definition
    for definition in json.loads(
        (Path(__file__).parent / "tools" / "definitions.json").read_text()
    )
}

Run = Callable[[AgentContext, dict[str, Any]], str]


class ToolBinding(BaseTool):
    run_fn: Run
    needs_confirmation: bool = False
    """Asks the user before it runs. When no one can be asked, it runs."""

    def _run(self, *args: Any, **kwargs: Any) -> str:
        raise RuntimeError("ToolRunMiddleware runs tool bindings")


def binding(name: str, run: Run, needs_confirmation: bool = False) -> ToolBinding:
    definition = DEFINITIONS[name]
    return ToolBinding(
        name=name,
        description=definition["description"],
        args_schema=definition["parameters"],
        run_fn=run,
        needs_confirmation=needs_confirmation,
    )


def string_arg(args: dict[str, Any], name: str) -> str:
    value = args.get(name)
    return value if isinstance(value, str) else ""


def int_arg(args: dict[str, Any], name: str) -> int:
    """0 for anything that isn't a number, as Go reads it."""
    value = args.get(name)
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str) and (match := re.match(r"\s*([+-]?\d+)", value)):
        return int(match[1])
    return 0


def optional_string(args: dict[str, Any], name: str) -> str | None:
    value = args.get(name)
    return value if isinstance(value, str) else None


def optional_int(args: dict[str, Any], name: str) -> int | None:
    return int_arg(args, name) if name in args else None


def optional_bool(args: dict[str, Any], name: str) -> bool | None:
    value = args.get(name)
    if isinstance(value, bool):
        return value
    if value == "true":
        return True
    if value == "false":
        return False
    return None


def optional_string_list(args: dict[str, Any], name: str) -> list[str] | None:
    if name not in args:
        return None
    value = args[name]
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]
