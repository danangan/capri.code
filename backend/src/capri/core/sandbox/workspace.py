import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from ..agent_secret.dto import SecretEnv
from ..security.redaction import redact_values
from .lima import workspace_root
from .secrets import (
    leaked_secret_in_command,
    prelude,
    refusal,
    secret_values,
    with_secrets,
)

# The worker's other variables include API keys, since DeepEval loads .env into them
ENV_NAMES = (
    "HOME",
    "USER",
    "LOGNAME",
    "SHELL",
    "TMPDIR",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "TERM",
)


def _search_path() -> str:
    path = os.environ.get("PATH") or "/usr/bin:/bin"
    if sys.prefix == sys.base_prefix:
        return path
    # Otherwise `python` would be the backend's, and tasks could change its packages
    venv_bin = str(Path(sys.prefix) / "bin")
    return os.pathsep.join(p for p in path.split(os.pathsep) if p != venv_bin)


class WorkspaceSandboxProvider:
    """Gives each task a folder, but no isolation: its commands run directly on this
    computer as the current user."""

    instructions = """<no_sandbox>
There is no VM: commands run directly on the user's computer, in a folder made for this \
work, and start instantly. Only create, change or delete files in that folder. Don't read or \
change anything else in the home folder, such as ~/.ssh, ~/.aws, ~/.config, shell profiles, \
keychains or browser data. Don't use sudo, install anything globally, change system settings, \
or stop processes you didn't start, and stop background processes you start. Run scripts from \
a cloned repository only when the work needs it.
</no_sandbox>"""

    def __init__(self, root: Path | None = None):
        self._root = root or workspace_root()

    def _env(self) -> dict[str, str]:
        env = {name: os.environ[name] for name in ENV_NAMES if name in os.environ}
        return env | {
            "PATH": _search_path(),
            # Keep git from using the user's identity and saved credentials
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
            # Keep git from using a repo that contains the workspace, e.g. in $HOME
            "GIT_CEILING_DIRECTORIES": str(self._root),
        }

    def create(self, id: str):
        (self._root / id).mkdir(mode=0o700, parents=True, exist_ok=True)

    def run_command(
        self, id: str, command: str, secrets: Sequence[SecretEnv] = ()
    ) -> subprocess.CompletedProcess:
        """`secrets`, such as a GitHub token, are set for this command only. Saved
        secrets never are, since the agent could read what it shouldn't here."""
        args = ["bash", "-lc", with_secrets(secrets, command)]
        workspace = self._root / id
        if not workspace.is_dir():
            return subprocess.CompletedProcess(args, 1, "", "Create the sandbox first")
        if leaked := leaked_secret_in_command(command, secrets):
            return subprocess.CompletedProcess(args, 1, "", refusal(leaked))
        try:
            result = subprocess.run(
                args,
                cwd=workspace,
                env=self._env(),
                input=prelude(secrets),
                capture_output=True,
                text=True,
                errors="replace",
                check=False,
            )
        except OSError as e:
            return subprocess.CompletedProcess(args, 1, "", str(e))
        values = secret_values(secrets)
        result.stdout = redact_values(result.stdout, values)
        result.stderr = redact_values(result.stderr, values)
        return result

    def stop(self, id: str):
        """Keeps the folder, as Lima does."""

    def discard(self, id: str):
        """Has nothing to delete: the folder is the workspace, which outlives the
        stop."""
