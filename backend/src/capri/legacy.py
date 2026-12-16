"""Moves what the app kept before it was renamed from loom.code to capri."""

import logging
import re
import subprocess
from pathlib import Path

from .core.sandbox.limactl import limactl

logger = logging.getLogger(__name__)

DIR_NAME = ".capri"
DATABASE_NAMES = {"capri.db", "capri-go.db"}
LEGACY_DIR_NAME = ".loom-code"
LEGACY_PREFIX = "loom-code."
# Sandboxes and base VMs. Their folders moved, so they can't be used again.
LEGACY_VM = re.compile(r"loom-code-(sandbox|base)-[\w-]+")
DELETE_TIMEOUT_SECONDS = 120


def move_legacy_data(database_path: Path) -> bool:
    """Moves ~/.loom-code to ~/.capri, and renames loom-code.db and its key, journal and
    backups. Only for the default database path, and only once. The app stops the old
    worker first. Returns whether it moved anything."""
    data_dir = database_path.parent
    new_dir = data_dir.parent
    old_dir = new_dir.with_name(LEGACY_DIR_NAME)
    if (
        database_path.name not in DATABASE_NAMES
        or new_dir.name != DIR_NAME
        or new_dir.exists()
        or not old_dir.is_dir()
    ):
        return False
    logger.info("Moving %s to %s", old_dir, new_dir)
    old_dir.rename(new_dir)
    if data_dir.is_dir():
        for path in data_dir.glob(f"{LEGACY_PREFIX}*"):
            path.rename(data_dir / f"capri.{path.name.removeprefix(LEGACY_PREFIX)}")
    return True


def delete_legacy_vms():
    """Best effort: Lima may not be installed, and `cleanup-sandboxes` can't find them."""
    try:
        names = limactl("list", "--format={{.Name}}").split()
    except (OSError, RuntimeError) as error:
        logger.warning("Could not list the old sandbox VMs: %s", error)
        return
    for name in filter(LEGACY_VM.fullmatch, names):
        try:
            limactl("delete", "--force", name, timeout=DELETE_TIMEOUT_SECONDS)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            logger.warning("Could not delete the old VM %s: %s", name, error)
