import shlex
import subprocess
from functools import cache

import requests
from langchain.chat_models import BaseChatModel
from langchain.tools import BaseTool, ToolRuntime, tool

from ..git.command import OPERATORS, refused_push, tokenize
from ..git.github import ForeignURLError
from .calculator import calculator
from .context import AgentContext
from .web_browser import create_web_browser


def _format(result: subprocess.CompletedProcess) -> str:
    return f"exit code: {result.returncode}\n{result.stdout}{result.stderr}"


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
        return {context.git_helper.default_branch(repo), context.base_branch} - {None}

    try:
        return refused_push(command, protected)
    except _NoRepoError:
        return "Refused: set repo to the repository (owner/name) you push to"
    except requests.RequestException as e:
        return f"Refused: couldn't look up the repository's default branch: {e}"


class SandboxClosedError(RuntimeError):
    pass


def ensure_sandbox(context: AgentContext) -> None:
    """Creates the sandbox on first use, once, even with parallel tool calls."""
    with context.sandbox_lock:
        if context.closed:
            raise SandboxClosedError(
                "The sandbox is stopped, since this work has ended"
            )
        if context.sandbox_ready:
            return
        # Set first, so a sandbox that fails to start is still cleaned up
        context.sandbox_created = True
        context.sandbox_provider.create(context.task_id)
        context.sandbox_ready = True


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

    return _format(
        runtime.context.sandbox_provider.run_command(runtime.context.task_id, command)
    )


@tool
def call_github_api(
    runtime: ToolRuntime[AgentContext],
    method: str,
    url: str,
    payload: dict | None = None,
) -> dict:
    """Call the git host's REST API (base URL given in the instructions) and return the JSON response. Doesn't need the sandbox. Use it to read a few files (GET <base>/repos/<repo>/contents/<path>?ref=<branch>, base64 content up to 1 MB, or a directory listing), issues and pull requests without cloning."""
    try:
        return runtime.context.git_helper.request(method, url, payload)
    except requests.HTTPError as e:
        return {"error": str(e), "response": e.response.text}
    except ForeignURLError as e:
        return {"error": str(e)}


@tool
def run_command(runtime: ToolRuntime[AgentContext], command: str) -> str:
    """Run a shell command in the sandbox and return its exit code and output. The first command starts the sandbox, which can take a while, so only use it to edit files, run code or tests, or search many files."""
    ensure_sandbox(runtime.context)
    return _format(
        runtime.context.sandbox_provider.run_command(runtime.context.task_id, command)
    )


def create_tools(model: BaseChatModel, context_window: int) -> list[BaseTool]:
    return [
        run_github_command,
        call_github_api,
        run_command,
        calculator,
        # A quarter of the window at 2 chars/token, like ToolOutputLimitMiddleware
        create_web_browser(model, max_chars=context_window // 2),
    ]


__all__ = ["create_tools", "ensure_sandbox"]
