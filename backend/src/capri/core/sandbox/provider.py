import shutil

from ..agent.context import SandboxProviderProtocol
from ..settings.store import UserConfigStore
from .lima import LimaSandboxProvider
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
