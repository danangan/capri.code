import json
from typing import Any

from langchain.tools import ToolRuntime, tool

from ...git.command import refused_push
from ...git.guard import add_creds, identity_refusal, unquote
from ..context import AgentContext
from .sandbox import ensure_sandbox, format_result


class _NoRepoError(Exception):
    pass


def _refusal(context: AgentContext, command: str, repo: str) -> str | None:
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


@tool
def run_github_command(
    runtime: ToolRuntime[AgentContext],
    command: str,
    require_creds: bool = False,
    repo: str | None = None,
) -> str:
    """Run a git command in the sandbox and return its exit code and output. Chained commands (&&, ;, |) work. Capri's commit identity is added to each git command; with require_creds, so are the git host's credentials. Set require_creds to true for clone, fetch, push, or any command that needs the git host. Set repo to the repository (owner/name) you push to when the task doesn't name one. Pushes must name the branch, and force-pushes, deleting remote branches or tags, and pushes to the base or default branch are refused. Pass command as it would be typed in a shell, without quotes around the whole command. Use run_gh_command for gh, and call_github_api for REST calls."""
    context = runtime.context
    command = unquote(command)
    if not repo or repo == "null":
        repo = context.repo
    if problem := identity_refusal(command):
        return problem
    if problem := _refusal(context, command, repo):
        return problem
    ensure_sandbox(context)
    # Every commit is authored as Capri: the identity is set in the environment, which
    # beats any user.name or user.email the agent sets
    helper = context.git_helper
    command = add_creds(
        command, helper.auth_command if require_creds else helper.identity_command
    )
    return format_result(context.sandbox_provider.run_command(context.task_id, command))


@tool
def call_github_api(
    runtime: ToolRuntime[AgentContext],
    method: str,
    url: str,
    payload: dict | None = None,
) -> str:
    """Call the git host's REST API (base URL given in the instructions) and return the JSON response. Doesn't need the sandbox. Use it to read a few files (GET <base>/repos/<repo>/contents/<path>?ref=<branch>, base64 content up to 1 MB, or a directory listing), issues and pull requests without cloning."""
    response: Any
    try:
        response = runtime.context.git_helper.request(method, url, payload)
    except Exception as e:  # noqa: BLE001
        response = {"error": str(e)}
    # Text, not the parsed JSON: a directory listing gives each entry
    # "type": "file" and a URL, which langchain would pass to the model as file
    # content blocks, and chat completions rejects those
    return json.dumps(response, ensure_ascii=False)
