import logging
import shutil

from ..agent.context import SandboxProviderProtocol
from ..settings.store import UserConfigStore
from .lima import LimaSandboxProvider, workspace_root
from .workspace import WorkspaceSandboxProvider

logger = logging.getLogger(__name__)


def create_sandbox_provider(
    user_config_store: UserConfigStore,
) -> SandboxProviderProtocol:
    """Lima, or this computer when the sandbox setting is off."""
    if not user_config_store.get().sandbox.enabled:
        return WorkspaceSandboxProvider()
    return LimaSandboxProvider()


def _lima() -> LimaSandboxProvider | None:
    """Whatever the sandbox setting, which may have changed since it was created."""
    if not shutil.which("limactl"):
        return None
    return LimaSandboxProvider()


def discard_sandbox(id: str):
    try:
        provider = _lima()
    except Exception:
        logger.exception("Failed to create the sandbox provider for discard: %s", id)
        return
    if provider is None:
        return
    try:
        provider.discard(id)
    except Exception:
        logger.exception("Failed to discard the sandbox %s", id)


def stop_sandbox(id: str):
    """Stops the VM and keeps what it holds, for a run that will continue."""
    try:
        provider = _lima()
    except Exception:
        logger.exception("Failed to create the sandbox provider for stop: %s", id)
        return
    if provider is None:
        return
    try:
        provider.stop(id)
    except Exception:
        logger.exception("Failed to stop the sandbox %s", id)


def delete_sandbox(id: str):
    """Deletes the sandbox's VM and workspace folder, for work that's gone, such as
    a deleted chat. Unlike stop, which keeps the folder for the next reply or run.
    The VM goes first, so a failure leaves the folder for cleanup-sandboxes."""
    discard_sandbox(id)
    path = workspace_root() / id
    try:
        shutil.rmtree(path)
    except FileNotFoundError:
        pass
    except OSError:
        logger.exception("Failed to delete the sandbox workspace %s at %s", id, path)
