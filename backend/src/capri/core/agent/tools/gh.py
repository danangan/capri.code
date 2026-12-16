"""The GitHub CLI, authenticated for each call only."""

from typing import Any

from ...agent_secret.dto import SecretEnv
from ...git.guard import shell_quote, unquote
from ..binding import ToolBinding, binding
from ..context import AgentContext
from .sandbox import ensure_sandbox, format_result

GH_COMMANDS = frozenset(
    {
        "api",
        "issue",
        "pr",
        "repo",
        "release",
        "run",
        "workflow",
        "label",
        "search",
        "status",
    }
)
REFUSED_GH_SUBCOMMANDS = {
    "repo clone": "clone with run_github_command instead",
    "repo fork": "it clones; fork with call_github_api instead",
    "repo sync": "sync with run_github_command instead",
    "pr checkout": "check out the branch with run_github_command instead",
    "repo delete": "deleting a repository isn't allowed",
}
GH_TOKEN_ENV = "GH_TOKEN"


def gh_refusal(args: list[str]) -> str:
    if not args:
        return (
            'Refused: give gh\'s arguments, e.g. ["issue", "list", "-R", "owner/name"]'
        )
    if args[0] not in GH_COMMANDS:
        return (
            f"Refused: gh {args[0]} isn't allowed. Allowed: api, issue, label, pr,"
            " release, repo, run, search, status, workflow"
        )
    if len(args) > 1 and (reason := REFUSED_GH_SUBCOMMANDS.get(f"{args[0]} {args[1]}")):
        return f"Refused: gh {args[0]} {args[1]}: {reason}"
    for arg in args:
        if arg == "--hostname" or arg.startswith("--hostname="):
            return "Refused: gh only talks to github.com"
    return ""


def gh_command(args: list[str]) -> str:
    """Runs gh in an empty folder, with a config of its own that's deleted after. The
    token comes from the command's environment, never its text."""
    quoted = " ".join(shell_quote(arg) for arg in args)
    return (
        f'dir=$(mktemp -d) && cd "$dir" && env GH_TOKEN="${GH_TOKEN_ENV}" '
        'GH_CONFIG_DIR="$dir/config" GH_PROMPT_DISABLED=1 GH_NO_UPDATE_NOTIFIER=1 '
        "GH_PAGER=cat NO_COLOR=1 GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 "
        f'gh {quoted}; status=$?; cd /; rm -rf "$dir"; exit $status'
    )


def _run_gh_command(context: AgentContext, args: dict[str, Any]) -> str:
    raw = args.get("args")
    gh_args = []
    for value in raw if isinstance(raw, list) else []:
        if not isinstance(value, str):
            return "Error: every argument must be a string"
        gh_args.append(unquote(value))
    if problem := gh_refusal(gh_args):
        return problem
    token_source = getattr(context.git_helper, "token", None)
    if not callable(token_source):
        return "Error: gh only works with GitHub. Use call_github_api instead."
    token = token_source()
    if not token:
        return "Error: no GitHub token is set. Ask the user to add one in Settings."
    ensure_sandbox(context)
    result = context.sandbox_provider.run_command(
        context.task_id, gh_command(gh_args), [SecretEnv(GH_TOKEN_ENV, token)]
    )
    return format_result(result)


def run_gh_command() -> ToolBinding:
    return binding("run_gh_command", _run_gh_command)
