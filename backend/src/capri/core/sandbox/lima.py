import pathlib
import shutil
import subprocess

from ..config import Config
from .base_vm import discard_unfinished_build, get_base_vm
from .limactl import limactl

# A fixed guest path, so the agent never sees the host username
GUEST_WORKSPACE_DIR = "/Users/capri/.capri/sandbox"
# Lima's socket path (~/.lima/<name>/ssh.sock.<16 chars>) must stay under 104 chars on macOS
VM_ID_LENGTH = 12
DISCARD_TIMEOUT_SECONDS = 120


def workspace_root() -> pathlib.Path:
    return Config().data_dir / "sandbox"


def vm_prefix() -> str:
    """Namespaced like the data dir, so dev and prod VMs never match each other's
    cleanup or discard."""
    return f"{Config().data_dir.name.lstrip('.')}-sandbox"


class LimaSandboxProvider:
    instructions = (
        "Commands run as root in a Debian 13 VM, so they don't need sudo. Python, Go, "
        "Node.js, Rust (cargo) and common build tools are already installed. The VM "
        "starts on the first command and that takes a while, so only run commands when "
        "you need them."
    )

    def __init__(
        self,
        workspace_dir: pathlib.Path | str | None = None,
        vm_instance_prefix: str | None = None,
    ):
        if not shutil.which("limactl"):
            raise RuntimeError("Lima is not installed in your system")

        self._workspace_dir = (
            pathlib.Path(workspace_dir)
            if workspace_dir is not None
            else workspace_root()
        )
        self._vm_instance_prefix = vm_instance_prefix or vm_prefix()

    def _name(self, id: str):
        return f"{self._vm_instance_prefix}-{id[:VM_ID_LENGTH]}"

    def _workspace(self, id: str) -> pathlib.Path:
        return self._workspace_dir / id

    def _guest_workspace(self, id: str) -> str:
        return f"{GUEST_WORKSPACE_DIR}/{id}"

    def create(self, id: str):
        path = self._workspace(id)
        path.mkdir(parents=True, exist_ok=True)

        name = self._name(id)
        limactl(
            "clone",
            "--tty=false",
            f"--mount-only={path}:w",
            f'--set=.mounts[0].mountPoint="{self._guest_workspace(id)}"',
            get_base_vm(),
            name,
        )
        limactl("start", "--tty=false", name)

    def run_command(self, id: str, command: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [
                "limactl",
                "shell",
                f"--workdir={self._guest_workspace(id)}",
                self._name(id),
                "sudo",
                "--set-home",
                "bash",
                "-lc",
                command,
            ],
            capture_output=True,
            text=True,
            check=False,
        )

    def stop(self, id: str):
        name = self._name(id)
        try:
            limactl("stop", name)
        finally:
            # Nothing else would delete it, since its run or reply is about to end
            limactl("delete", "--force", name, timeout=DISCARD_TIMEOUT_SECONDS)

    def discard(self, id: str):
        """Deletes the VM in any state, such as partly started, or does nothing if
        there isn't one. Also cleans up if it was killed while building the base VM."""
        try:
            limactl(
                "delete", "--force", self._name(id), timeout=DISCARD_TIMEOUT_SECONDS
            )
        finally:
            discard_unfinished_build()
