import subprocess

from ...git.guard import unquote
from ..binding import ToolBinding, binding, string_arg
from ..context import AgentContext, KeyValueProvider


def format_result(result: subprocess.CompletedProcess) -> str:
    return f"exit code: {result.returncode}\n{result.stdout}{result.stderr}"


class SandboxClosedError(RuntimeError):
    def __init__(self):
        super().__init__("The sandbox is stopped, since this work has ended")


def ensure_sandbox(context: AgentContext) -> None:
    """Creates the sandbox on first use, once, even with parallel tool calls."""
    with context.sandbox_lock:
        if context.closed:
            raise SandboxClosedError
        if context.sandbox_ready:
            return
        # Before it exists, since a VM gets its commands' environment from its provider
        if isinstance(context.sandbox_provider, KeyValueProvider):
            context.sandbox_provider.set_secret_env(context.secrets)
        # Set first, so a sandbox that fails to start is still cleaned up
        context.sandbox_created = True
        context.sandbox_provider.create(context.task_id)
        context.sandbox_ready = True


def _run_command(context: AgentContext, args: dict) -> str:
    command = unquote(string_arg(args, "command"))
    ensure_sandbox(context)
    return format_result(context.sandbox_provider.run_command(context.task_id, command))


def run_command() -> ToolBinding:
    return binding("run_command", _run_command)
