"""The tools about tasks: a chat's to create, edit and discover them, and a run's to read
its own task's runs."""

from typing import Any

from ...tasks.run_context import RunContextTools
from ...tasks.task_discovery import TaskDiscoveryTools
from ...tasks.task_fields import TaskChange, TaskFields
from ...tasks.task_tools import TaskTools
from ..binding import (
    ToolBinding,
    binding,
    int_arg,
    optional_bool,
    optional_int,
    optional_string,
    optional_string_list,
    string_arg,
)


def _required(args: dict[str, Any], name: str, error: str) -> str:
    if value := string_arg(args, name):
        return value
    raise ValueError(error)


def task_tool_bindings(tools: TaskTools) -> list[ToolBinding]:
    """They change the user's tasks, so the user confirms each call."""

    def create(_, args: dict[str, Any]) -> str:
        return tools.create(
            TaskFields(
                instruction=string_arg(args, "instruction"),
                title=optional_string(args, "title"),
                repos=optional_string_list(args, "repos"),
                system_prompt=optional_string(args, "system_prompt"),
                model=string_arg(args, "model"),
                timeout_minutes=optional_int(args, "timeout_minutes"),
                schedule=optional_string(args, "schedule"),
                timezone=optional_string(args, "timezone"),
            )
        )

    def edit(_, args: dict[str, Any]) -> str:
        task_id = _required(args, "task_id", "give the task_id, from list_tasks")
        return tools.edit(
            task_id,
            TaskChange(
                title=optional_string(args, "title"),
                instruction=optional_string(args, "instruction"),
                repos=optional_string_list(args, "repos"),
                system_prompt=optional_string(args, "system_prompt"),
                model=optional_string(args, "model"),
                timeout_minutes=optional_int(args, "timeout_minutes"),
                schedule=optional_string(args, "schedule"),
                timezone=optional_string(args, "timezone"),
            ),
        )

    return [
        binding("create_task", create, needs_confirmation=True),
        binding("edit_task", edit, needs_confirmation=True),
    ]


def run_context_tool_bindings(tools: RunContextTools) -> list[ToolBinding]:
    def detail(_, args: dict[str, Any]) -> str:
        return tools.detail(
            _required(args, "id", "give the run's id, from get_previous_runs")
        )

    return [
        binding("get_current_run", lambda _, args: tools.current()),
        binding(
            "get_previous_runs",
            lambda _, args: tools.previous(
                int_arg(args, "limit"), string_arg(args, "status")
            ),
        ),
        binding("get_run_detail", detail),
    ]


def task_discovery_tool_bindings(tools: TaskDiscoveryTools) -> list[ToolBinding]:
    def task_id(args: dict[str, Any]) -> str:
        return _required(args, "task_id", "give the task_id, from list_tasks")

    def run_id(args: dict[str, Any]) -> str:
        return _required(args, "run_id", "give the run_id, from list_task_runs")

    def search_logs(_, args: dict[str, Any]) -> str:
        run = run_id(args)
        text = _required(args, "text", "give the text to search for")
        return tools.search_task_run_logs(
            run, text, int_arg(args, "limit"), int_arg(args, "offset")
        )

    return [
        binding(
            "list_tasks",
            lambda _, args: tools.list_tasks(
                string_arg(args, "search"),
                string_arg(args, "status"),
                optional_bool(args, "scheduled"),
                int_arg(args, "limit"),
                int_arg(args, "offset"),
            ),
        ),
        binding("get_task", lambda _, args: tools.get_task(task_id(args))),
        binding(
            "list_task_runs",
            lambda _, args: tools.list_task_runs(
                task_id(args),
                int_arg(args, "limit"),
                int_arg(args, "offset"),
                string_arg(args, "status"),
                string_arg(args, "order"),
            ),
        ),
        binding("get_task_run", lambda _, args: tools.get_task_run(run_id(args))),
        binding("search_task_run_logs", search_logs),
        binding(
            "get_task_run_logs",
            lambda _, args: tools.get_task_run_logs(
                run_id(args),
                int_arg(args, "limit"),
                int_arg(args, "offset"),
                string_arg(args, "order"),
            ),
        ),
    ]
