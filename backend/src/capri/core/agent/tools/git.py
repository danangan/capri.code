import json
import shlex
from functools import cache

import requests
from langchain.tools import ToolRuntime, tool

from ...git.command import OPERATORS, refused_push, tokenize
from ...git.github import ForeignURLError
from ..context import AgentContext
from .sandbox import ensure_sandbox, format_result


def _add_creds(command: str, auth) -> str:
    """Adds credentials to each `git` invocation in a (possibly chained) command, leaving
    shell operators and non-git commands intact. `auth` maps a git argv to its credentialed
    form."""
    out: list[str] = []
    segment: list[str] = []

    def flush():
        if not segment:
            return
        args = auth(segment) if segment[0] == "git" else segment
        out.append(" ".join(shlex.quote(a) for a in args))

    for token in tokenize(command):
        if token in OPERATORS:
            flush()
            segment = []
            out.append(token)
        else:
            segment.append(token)
    flush()
    return " ".join(out)


class _NoRepoError(Exception):
    pass


def _refusal(context: AgentContext, command: str, repo: str) -> str | None:
    @cache
    def protected() -> set[str]:
        if not repo:
            raise _NoRepoError
        branches = {context.git_helper.default_branch(repo)}
        if context.base_branch:
            branches.add(context.base_branch)
        return branches

    try:
        return refused_push(command, protected)
    except _NoRepoError:
        return "Refused: set repo to the repository (owner/name) you push to"
    except requests.RequestException as e:
        return f"Refused: couldn't look up the repository's default branch: {e}"


@tool
def run_github_command(
    runtime: ToolRuntime[AgentContext],
    command: str,
    require_creds: bool = False,
    repo: str | None = None,
) -> str:
    """Run a git command in the sandbox. If this command requires credentials for the git host (e.g. clone, fetch, push), set require_creds to True. To push with several repositories, or none in the instructions, set repo to the one (owner/name) you push to. Chained commands (&&, ;, |) are supported; credentials are added only to the git commands. Pushes must name the branch, and force-pushes, deleting remote branches or tags, and pushes to the base or default branch are refused."""
    if refusal := _refusal(runtime.context, command, repo or runtime.context.repo):
        return refusal
    ensure_sandbox(runtime.context)
    if require_creds:
        command = _add_creds(
            command,
            runtime.context.git_helper.auth_command,
        )

    return format_result(
        runtime.context.sandbox_provider.run_command(runtime.context.task_id, command)
    )


@tool
def call_github_api(
    runtime: ToolRuntime[AgentContext],
    method: str,
    url: str,
    payload: dict | None = None,
) -> str:
    """Call the git host's REST API (base URL given in the instructions) and return the JSON response. Doesn't need the sandbox. Use it to read a few files (GET <base>/repos/<repo>/contents/<path>?ref=<branch>, base64 content up to 1 MB, or a directory listing), issues and pull requests without cloning."""
    try:
        response = runtime.context.git_helper.request(method, url, payload)
    except requests.HTTPError as e:
        response = {
            "error": str(e),
            "response": e.response.text if e.response is not None else "",
        }
    except ForeignURLError as e:
        response = {"error": str(e)}
    # Text, not the parsed JSON: a directory listing gives each entry
    # "type": "file" and a URL, which langchain would pass to the model as file
    # content blocks, and chat completions rejects those
    return json.dumps(response, ensure_ascii=False)
