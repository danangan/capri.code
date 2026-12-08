import subprocess

from langchain.tools import ToolRuntime, tool

from ..context import AgentContext


def format_result(result: subprocess.CompletedProcess) -> str:
    return f"exit code: {result.returncode}\n{result.stdout}{result.stderr}"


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
def run_command(runtime: ToolRuntime[AgentContext], command: str) -> str:
    """Run a shell command in the sandbox and return its exit code and output. The first command starts the sandbox, which can take a while, so only use it to edit files, run code or tests, or search many files."""
    ensure_sandbox(runtime.context)
    return format_result(
        runtime.context.sandbox_provider.run_command(runtime.context.task_id, command)
    )
