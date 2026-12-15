"""Builds the VM that sandboxes are cloned from, so they don't each have to install
everything in base.yaml."""

import fcntl
import hashlib
import logging
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from ..config import Config
from .limactl import limactl

logger = logging.getLogger(__name__)

TEMPLATE = Path(__file__).with_name("base.yaml")
DELETE_TIMEOUT_SECONDS = 120


def prefix() -> str:
    """Namespaced like the data dir, so dev and prod build and keep their own base VM."""
    return f"{Config().data_dir.name.lstrip('.')}-base"


def building() -> str:
    return f"{prefix()}-building"


CHECK = (
    "set -e; test -e /etc/capri-sandbox; gcc --version; git --version; gh --version;"
    " python --version; pip --version; go version; node --version; npm --version;"
    " pnpm --version; cargo --version; cargo clippy --version; rustfmt --version"
)


def _name() -> str:
    return f"{prefix()}-{hashlib.sha256(TEMPLATE.read_bytes()).hexdigest()[:8]}"


def _delete(name: str):
    try:
        limactl("delete", "--force", name, timeout=DELETE_TIMEOUT_SECONDS)
    except RuntimeError as e:
        logger.debug("%s", e)


@contextmanager
def _lock(wait: bool) -> Generator[None]:
    """The OS releases it if the process dies. Raises BlockingIOError if it's locked
    and `wait` is false."""
    path = Config().data_dir / "sandbox-base.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as file:
        fcntl.flock(file, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        yield


def _build(name: str):
    logger.info("Building the sandbox base VM, which takes a few minutes")
    _delete(building())
    try:
        limactl("create", "--tty=false", f"--name={building()}", str(TEMPLATE))
        limactl("start", "--tty=false", "--timeout=30m", building())
        # Lima can start a VM whose provisioning failed
        limactl(
            *("shell", "--workdir=/", building()),
            *("sudo", "--set-home", "bash", "-lc", CHECK),
        )
        # Only a stopped VM can be renamed or cloned
        limactl("stop", building())
        limactl("rename", "--tty=false", building(), name)
    except BaseException:
        _delete(building())
        raise
    logger.info("Built %s", name)


def get_base_vm() -> str:
    """Returns the name of the base VM for the current template, and builds it first if
    it doesn't exist. Deletes ones for older templates after that."""
    name = _name()
    # Tasks, chats and evals can all need it at once
    with _lock(wait=True):
        names = limactl("list", "--quiet").split()
        if name not in names:
            _build(name)
            for old in names:
                if old.startswith(f"{prefix()}-") and old != building():
                    _delete(old)
    return name


def discard_unfinished_build():
    """Deletes what's left if the process building it was killed. Its VM would keep
    running."""
    try:
        with _lock(wait=False):
            _delete(building())
    except BlockingIOError:
        pass  # Another process is building it
