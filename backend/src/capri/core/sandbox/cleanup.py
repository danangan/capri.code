"""Deletes stale sandbox VMs and workspaces. Previews unless --delete is passed."""

import argparse
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select, union
from sqlalchemy.exc import SQLAlchemyError

from ..chats.db_models import Chat
from ..config import Config
from ..db.engine import DatabaseKeyError, create_sqlite_engine
from ..tasks.db_models import UNFINISHED, Run
from .lima import VM_ID_LENGTH, list_vms, vm_prefix, workspace_root

# Run and chat ids are UUIDs: the app's have dashes, the evals' don't
WORKSPACE_PATTERN = re.compile(
    r"[0-9a-f]{32}|[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}"
)


@dataclass
class Sandbox:
    vm_name: str | None = None
    vm_dir: Path | None = None
    vm_status: str | None = None
    workspaces: list[Path] = field(default_factory=list)

    @property
    def paths(self) -> list[Path]:
        return [*([self.vm_dir] if self.vm_dir else []), *self.workspaces]

    def last_used(self) -> float:
        # Starting or stopping a VM adds or removes files in its directory
        times = []
        for path in self.paths:
            try:
                times.append(path.stat().st_mtime)
            except OSError:
                pass
        return max(times, default=0)

    def is_stale(self, cutoff: float) -> bool:
        return self.vm_status in (None, "", "Stopped") and self.last_used() < cutoff

    def delete(self):
        # Without --force, limactl refuses to delete a VM that has since started.
        # The VM goes first so that a failure leaves its workspace in place.
        if self.vm_name:
            subprocess.run(
                ["limactl", "delete", "--tty=false", self.vm_name], check=True
            )
        for workspace in self.workspaces:
            shutil.rmtree(workspace)


def find_workspaces(workspace_root: Path) -> dict[str, Sandbox]:
    """Groups the workspace folders by the id prefix they share."""
    sandboxes: dict[str, Sandbox] = {}
    if workspace_root.is_dir():
        for path in workspace_root.iterdir():
            if (
                path.is_dir()
                and not path.is_symlink()
                and WORKSPACE_PATTERN.fullmatch(path.name)
            ):
                key = path.name[:VM_ID_LENGTH]
                sandboxes.setdefault(key, Sandbox()).workspaces.append(path)
    return sandboxes


def find_sandboxes(workspace_root: Path) -> dict[str, Sandbox]:
    """Groups each VM with its workspace by the id prefix they share."""
    # Workspaces first: one created after this scan is left for the next run, whereas
    # listing VMs first could make a new sandbox's workspace look like it has no VM.
    sandboxes = find_workspaces(workspace_root)
    vm_pattern = re.compile(rf"{re.escape(vm_prefix())}-([0-9a-f-]{{{VM_ID_LENGTH}}})")
    for vm in list_vms():
        if match := vm_pattern.fullmatch(str(vm.get("name", ""))):
            sandbox = sandboxes.setdefault(match[1], Sandbox())
            sandbox.vm_name = vm["name"]
            sandbox.vm_dir = Path(vm["dir"]) if vm.get("dir") else None
            sandbox.vm_status = vm.get("status")
    return sandboxes


def find_keys_in_use(database_path: Path) -> set[str]:
    """Chats use their folder again, and unfinished runs don't always have a VM."""
    # Not the stores, which would create a missing database
    query = union(select(Chat.id), select(Run.id).where(Run.status.in_(UNFINISHED)))
    with create_sqlite_engine(database_path, read_only=True).connect() as conn:
        ids = conn.scalars(query).all()
    return {id[:VM_ID_LENGTH] for id in ids}


def disk_usage(path: Path) -> int:
    # VM disks are sparse, so count allocated blocks instead of file sizes
    total = 0
    for root, dirs, files in path.walk(on_error=lambda _: None):
        for name in [*dirs, *files]:
            try:
                total += (root / name).lstat().st_blocks * 512
            except OSError:
                pass
    return total


def stale_keys(
    sandboxes: dict[str, Sandbox], in_use: set[str], cutoff: float
) -> list[str]:
    """The sandboxes nothing uses that are stopped or missing, and were last used before
    the cutoff. A running VM is never one."""
    return sorted(
        key
        for key, sandbox in sandboxes.items()
        if key not in in_use and sandbox.is_stale(cutoff)
    )


class CleanupError(Exception):
    pass


def stale_sandboxes(hours: float) -> tuple[dict[str, Sandbox], list[str]]:
    """Skips saved chats and unfinished runs."""
    try:
        sandboxes = find_sandboxes(workspace_root())
    except RuntimeError as e:
        raise CleanupError(f"could not list the sandboxes: {e}") from e
    database_path = Config().database_path
    try:
        # After finding the sandboxes, so it includes every chat and run they're for
        in_use = find_keys_in_use(database_path)
    except (SQLAlchemyError, DatabaseKeyError) as e:
        raise CleanupError(f"{database_path} can't be read: {e}") from e
    cutoff = time.time() - hours * 3600
    return sandboxes, stale_keys(sandboxes, in_use, cutoff)


def delete_stale_sandboxes(hours: float) -> list[str]:
    """Deletes the sandboxes stopped and unused for this many hours, and returns their
    keys. The cleanup worker runs it, so a finished task's VM and folder stay until
    they're this old. Nothing is deleted if the database can't be read, since that's
    what says which sandboxes are in use."""
    if not shutil.which("limactl"):
        raise CleanupError("limactl is required")
    sandboxes, stale = stale_sandboxes(hours)
    deleted = []
    for key in stale:
        try:
            sandboxes[key].delete()
        except (OSError, subprocess.CalledProcessError) as e:
            raise CleanupError(f"{key}: {e}") from e
        deleted.append(key)
    return deleted


def cleanup_sandboxes(hours: float, delete: bool) -> int:
    """Deletes sandboxes unused for this many hours, or previews them. Returns the
    process exit code."""
    # Rejects nan too. A new VM is briefly "Stopped" before its first start.
    if not hours >= 1:
        print("cleanup-sandboxes: --hours must be at least 1", file=sys.stderr)
        return 2
    if not shutil.which("limactl"):
        print("limactl is required", file=sys.stderr)
        return 1
    try:
        sandboxes, stale = stale_sandboxes(hours)
    except CleanupError as e:
        print(f"Nothing was deleted, because {e}", file=sys.stderr)
        return 1

    total = 0
    failed = False
    for key in stale:
        sandbox = sandboxes[key]
        size = sum(disk_usage(path) for path in sandbox.paths)
        age_hours = (time.time() - sandbox.last_used()) / 3600
        parts = [
            *(["VM"] if sandbox.vm_name else []),
            *(["workspace"] if sandbox.workspaces else []),
        ]
        print(
            f"{key}  {' + '.join(parts)}  {size / 1e9:.2f} GB  unused for {age_hours:.0f}h"
        )
        if delete:
            try:
                sandbox.delete()
            except (OSError, subprocess.CalledProcessError) as e:
                print(f"{key}  failed: {e}", file=sys.stderr)
                failed = True
                continue
        total += size

    kept = f"{len(sandboxes) - len(stale)} in use or recent kept"
    if delete:
        print(f"Deleted up to {total / 1e9:.1f} GB, {kept}")
    else:
        print(f"Would delete {len(stale)}, up to {total / 1e9:.1f} GB, {kept}")
        if stale:
            print("Run again with --delete to delete them")
    return 1 if failed else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--hours",
        type=float,
        default=24,
        help="only include sandboxes unused for this long (default: %(default)s)",
    )
    parser.add_argument(
        "--delete", action="store_true", help="delete instead of previewing"
    )
    args = parser.parse_args()
    if code := cleanup_sandboxes(args.hours, args.delete):
        sys.exit(code)
