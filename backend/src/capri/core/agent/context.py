import logging
import subprocess
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from threading import Lock
from typing import Any, Protocol, runtime_checkable

from ..agent_secret.dto import SecretEnv, SecretMeta

logger = logging.getLogger(__name__)


@runtime_checkable
class SandboxProviderProtocol(Protocol):
    instructions: str
    """Added to the system prompt."""

    def create(self, id: str) -> None: ...

    def discard(self, id: str) -> None:
        """Deletes what stop keeps, if the sandbox has anything to delete. The workspace
        provider doesn't, since there its folder is the workspace it keeps."""
        ...

    def stop(self, id: str) -> None:
        """Ends the work and keeps what the sandbox holds, for a run that can be
        retried or a chat's next reply."""
        ...

    def run_command(
        self, id: str, command: str, secrets: Sequence[SecretEnv] = ()
    ) -> subprocess.CompletedProcess:
        """`secrets` are set for this command only, through stdin rather than host
        argv, and redacted from its output."""
        ...


@runtime_checkable
class KeyValueProvider(Protocol):
    """A sandbox that hands its commands the saved secrets as environment variables.
    The workspace one doesn't, since its commands run on the user's computer, where the
    agent could read what it shouldn't."""

    def set_secret_env(self, secrets: Sequence[SecretEnv]) -> None: ...


@runtime_checkable
class GitHelperProtocol(Protocol):
    def request(self, method: str, url: str, payload: Any = None) -> Any: ...

    def identity_command(self, args: list[str]) -> list[str]:
        """Adds the author identity to a `git ...` argv."""
        ...

    def auth_command(self, args: list[str]) -> list[str]:
        """Adds credentials and the author identity to a `git ...` argv."""
        ...

    def default_branch(self, repo: str) -> str: ...


@dataclass
class AgentContext:
    task_id: str
    repo: str
    git_helper: GitHelperProtocol
    sandbox_provider: SandboxProviderProtocol
    base_branch: str | None = None
    # Set before the provider creates the sandbox, so a failed start is still cleaned up
    sandbox_created: bool = False
    sandbox_ready: bool = False
    # Set by close, after which no sandbox may be created
    closed: bool = False
    todos: list[dict] = field(default_factory=list)
    """The agent's todo list, from write_todos."""
    secrets: list[SecretEnv] = field(default_factory=list)
    """What the sandbox's commands find in the environment, as the user saved them when
    this run or reply started."""
    secret_metas: list[SecretMeta] = field(default_factory=list)
    """The saved secrets without their values, so the agent can find out what it has."""
    retain_sandbox: bool = False
    """Keeps the VM when the work ends, so a run's files are still there to retry with,
    until the cleanup worker deletes it. A chat drops its VM, since it uses the same
    name for its next reply."""
    sandbox_lock: Lock = field(default_factory=Lock, repr=False, compare=False)

    def close(self):
        """Stops the sandbox, if the agent created it. Waits for one that's starting, and
        no tool call can create another after."""
        with self.sandbox_lock:
            self.closed = True
        if not self.sandbox_created:
            return
        # A chat reuses the id for its next reply, so its VM goes rather than being
        # started again with whatever the last reply left installed
        if not self.retain_sandbox:
            try:
                self.sandbox_provider.discard(self.task_id)
                return
            except Exception:
                logger.exception("Failed to discard the sandbox %s", self.task_id)
        try:
            self.sandbox_provider.stop(self.task_id)
        except Exception:
            logger.exception("Failed to stop the sandbox %s", self.task_id)


@contextmanager
def agent_context(
    id: str,
    repo: str,
    git_helper: GitHelperProtocol,
    sandbox_provider: SandboxProviderProtocol,
    base_branch: str | None = None,
) -> Generator[AgentContext]:
    """Stops the sandbox afterwards, if the agent created it. Tools create it on first
    use, with ensure_sandbox."""
    context = AgentContext(id, repo, git_helper, sandbox_provider, base_branch)
    try:
        yield context
    finally:
        context.close()
