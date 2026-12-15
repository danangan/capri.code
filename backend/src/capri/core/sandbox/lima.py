import json
import pathlib
import shutil
import subprocess
import threading
from collections.abc import Sequence

from ..agent_secret.dto import SecretEnv
from ..config import Config
from ..security.redaction import redact_values
from .base_vm import discard_unfinished_build, get_base_vm
from .limactl import limactl
from .secrets import (
    leaked_secret_in_command,
    prelude,
    refusal,
    secret_values,
    with_secrets,
)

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


def list_vms() -> list[dict]:
    """limactl list --json, one VM per line. Lines that aren't JSON are skipped."""
    vms = []
    for line in limactl("list", "--json").splitlines():
        if not line.strip():
            continue
        try:
            vm = json.loads(line)
        except ValueError:
            continue
        if isinstance(vm, dict):
            vms.append(vm)
    return vms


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
        self._secrets_lock = threading.Lock()
        self._secrets: list[SecretEnv] = []

    def set_secret_env(self, secrets: Sequence[SecretEnv]):
        """What each later command finds in its environment."""
        ordered = sorted(secrets, key=lambda secret: secret.name)
        with self._secrets_lock:
            self._secrets = ordered

    def _name(self, id: str):
        return f"{self._vm_instance_prefix}-{id[:VM_ID_LENGTH]}"

    def _workspace(self, id: str) -> pathlib.Path:
        return self._workspace_dir / id

    def _guest_workspace(self, id: str) -> str:
        return f"{GUEST_WORKSPACE_DIR}/{id}"

    def _vm_status(self, id: str) -> str | None:
        """The VM's status, or None if it doesn't exist."""
        try:
            vms = list_vms()
        except RuntimeError:
            return None
        name = self._name(id)
        for vm in vms:
            if vm.get("name") == name:
                return str(vm.get("status", ""))
        return None

    def create(self, id: str):
        path = self._workspace(id)
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        base = get_base_vm()
        name = self._name(id)
        # A VM left stopped for this id, such as one the cleanup worker hasn't deleted
        # yet, keeps its disk and is started again instead of cloned over
        status = self._vm_status(id)
        if status is not None:
            if status != "Running":
                limactl("start", "--tty=false", name)
            return
        limactl(
            "clone",
            "--tty=false",
            f"--mount-only={path}:w",
            f'--set=.mounts[0].mountPoint="{self._guest_workspace(id)}"',
            base,
            name,
        )
        limactl("start", "--tty=false", name)

    def run_command(
        self, id: str, command: str, secrets: Sequence[SecretEnv] = ()
    ) -> subprocess.CompletedProcess:
        """`secrets`, such as a GitHub token, are added to the provider's for this
        command only."""
        with self._secrets_lock:
            all_secrets = [*self._secrets, *secrets]
        args = [
            "limactl",
            "shell",
            f"--workdir={self._guest_workspace(id)}",
            self._name(id),
            "sudo",
            "--set-home",
            "bash",
            "-lc",
            with_secrets(all_secrets, command),
        ]
        if leaked := leaked_secret_in_command(command, all_secrets):
            return subprocess.CompletedProcess(args, 1, "", refusal(leaked))
        try:
            result = subprocess.run(
                args,
                input=prelude(all_secrets),
                capture_output=True,
                text=True,
                errors="replace",
                check=False,
            )
        except OSError as e:
            result = subprocess.CompletedProcess(args, 1, "", str(e))
        # Before the values go anywhere they aren't meant to, such as a file that
        # outlives the run
        values = secret_values(all_secrets)
        result.stdout = redact_values(result.stdout, values)
        result.stderr = redact_values(result.stderr, values)
        return result

    def stop(self, id: str):
        """Stops the VM and keeps its disk, so a finished task's data is still there to
        retry with. The cleanup worker deletes it once it has gone unused long enough."""
        status = self._vm_status(id)
        # A VM that never started, or is already stopped, has nothing to stop
        if status is None or status == "Stopped":
            return
        limactl("stop", self._name(id), timeout=DISCARD_TIMEOUT_SECONDS)

    def discard(self, id: str):
        """Deletes the VM in any state, such as partly started, or does nothing if
        there isn't one. Also cleans up if it was killed while building the base VM."""
        try:
            limactl(
                "delete", "--force", self._name(id), timeout=DISCARD_TIMEOUT_SECONDS
            )
        finally:
            discard_unfinished_build()
