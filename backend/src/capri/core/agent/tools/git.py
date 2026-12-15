import json
from typing import Any

from ...git.command import refused_push
from ...git.guard import add_creds, identity_refusal, unquote
from ..binding import ToolBinding, binding, string_arg
from ..context import AgentContext
from .sandbox import ensure_sandbox, format_result


class _NoRepoError(Exception):
    pass


def refusal(context: AgentContext, command: str, repo: str) -> str | None:
    """Protected branches are only looked up for a push, so other git commands work
    without a repo."""

    def protected() -> list[str]:
        if not repo:
            raise _NoRepoError
        branches = [context.git_helper.default_branch(repo)]
        if context.base_branch:
            branches.append(context.base_branch)
        return branches

    try:
        return refused_push(command, protected)
    except _NoRepoError:
        return "Refused: set repo to the repository (owner/name) you push to"
    except Exception as e:  # noqa: BLE001
        return f"Refused: couldn't look up the repository's default branch: {e}"


def _run_github_command(context: AgentContext, args: dict[str, Any]) -> str:
    command = unquote(string_arg(args, "command"))
    repo = string_arg(args, "repo")
    if not repo or repo == "null":
        repo = context.repo
    if problem := identity_refusal(command):
        return problem
    if problem := refusal(context, command, repo):
        return problem
    ensure_sandbox(context)
    # Every commit is authored as Capri: the identity is set in the environment, which
    # beats any user.name or user.email the agent sets
    helper = context.git_helper
    require_creds = args.get("require_creds") is True
    command = add_creds(
        command, helper.auth_command if require_creds else helper.identity_command
    )
    return format_result(context.sandbox_provider.run_command(context.task_id, command))


def _call_github_api(context: AgentContext, args: dict[str, Any]) -> str:
    response: Any
    try:
        response = context.git_helper.request(
            string_arg(args, "method"), string_arg(args, "url"), args.get("payload")
        )
    except Exception as e:  # noqa: BLE001
        response = {"error": str(e)}
    try:
        return json.dumps(response, ensure_ascii=False, separators=(",", ":"))
    except TypeError:
        return str(response)


def run_github_command() -> ToolBinding:
    return binding("run_github_command", _run_github_command)


def call_github_api() -> ToolBinding:
    return binding("call_github_api", _call_github_api)
