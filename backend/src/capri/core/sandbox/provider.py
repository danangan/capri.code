import shutil
from pathlib import Path

from ..agent.context import SandboxProviderProtocol
from ..settings.store import UserConfigStore
from .lima import WORKSPACE_DIR, LimaSandboxProvider
from .workspace import WorkspaceSandboxProvider


def create_sandbox_provider(
    user_config_store: UserConfigStore,
) -> SandboxProviderProtocol:
    sandbox = user_config_store.get().sandbox
    if not sandbox.enabled:
        return WorkspaceSandboxProvider()
    return LimaSandboxProvider()


def discard_sandbox(id: str):
    # Whatever the sandbox setting, which may have changed since it was created
    if shutil.which("limactl"):
        LimaSandboxProvider().discard(id)


def delete_sandbox(id: str):
    """Deletes the sandbox's VM and workspace folder, for work that's gone, such as
    a deleted chat. Unlike stop, which keeps the folder for the next reply or run.
    The VM goes first, so a failure leaves the folder for cleanup-sandboxes."""
    discard_sandbox(id)
    shutil.rmtree(Path.home() / WORKSPACE_DIR / id, ignore_errors=True)
