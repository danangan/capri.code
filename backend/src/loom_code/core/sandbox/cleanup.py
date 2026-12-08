"""Deletes stale sandbox VMs and workspaces. Previews unless --delete is passed."""

import argparse
import json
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
from .lima import VM_ID_LENGTH, VM_PREFIX, WORKSPACE_DIR

# Run and chat ids are UUIDs: the app's have dashes, the evals' don't
WORKSPACE_PATTERN = re.compile(
    r"[0-9a-f]{32}|[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}"
)
VM_PATTERN = re.compile(rf"{re.escape(VM_PREFIX)}-([0-9a-f-]{{{VM_ID_LENGTH}}})")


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
        return max(path.stat().st_mtime for path in self.paths)

    def is_stale(self, cutoff: float) -> bool:
        return self.vm_status in (None, "Stopped") and self.last_used() < cutoff

    def delete(self):
        # Without --force, limactl refuses to delete a VM that has since started.
        # The VM goes first so that a failure leaves its workspace in place.
        if self.vm_name:
            subprocess.run(
                ["limactl", "delete", "--tty=false", self.vm_name], check=True
            )
        for workspace in self.workspaces:
            shutil.rmtree(workspace)


def find_sandboxes(workspace_root: Path) -> dict[str, Sandbox]:
    """Groups each VM with its workspace by the id prefix they share."""
    sandboxes: dict[str, Sandbox] = {}

    # Workspaces first: one created after this scan is left for the next run, whereas
    # listing VMs first could make a new sandbox's workspace look like it has no VM.
    if workspace_root.is_dir():
        for path in workspace_root.iterdir():
            if (
                path.is_dir()
                and not path.is_symlink()
                and WORKSPACE_PATTERN.fullmatch(path.name)
            ):
                key = path.name[:VM_ID_LENGTH]
                sandboxes.setdefault(key, Sandbox()).workspaces.append(path)

    output = subprocess.run(
        ["limactl", "list", "--json"], check=True, stdout=subprocess.PIPE, text=True
    ).stdout
    for line in output.splitlines():
        vm = json.loads(line)
        if match := VM_PATTERN.fullmatch(vm["name"]):
            sandbox = sandboxes.setdefault(match[1], Sandbox())
            sandbox.vm_name = vm["name"]
            sandbox.vm_dir = Path(vm["dir"])
            sandbox.vm_status = vm["status"]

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
    return sum(p.lstat().st_blocks * 512 for p in path.rglob("*"))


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
    # Rejects nan too. A new VM is briefly "Stopped" before its first start.
    if not args.hours >= 1:
        parser.error("--hours must be at least 1")

    if not shutil.which("limactl"):
        sys.exit("limactl is required")

    sandboxes = find_sandboxes(Path.home() / WORKSPACE_DIR)
    database_path = Config().database_path
    try:
        # After finding the sandboxes, so it includes every chat and run they're for
        in_use = find_keys_in_use(database_path)
    except (SQLAlchemyError, DatabaseKeyError) as e:
        sys.exit(f"Nothing was deleted, because {database_path} can't be read: {e}")
    cutoff = time.time() - args.hours * 3600
    stale = {
        key: sandbox
        for key, sandbox in sorted(sandboxes.items())
        if key not in in_use and sandbox.is_stale(cutoff)
    }

    total = 0
    failed = False
    for key, sandbox in stale.items():
        size = sum(disk_usage(path) for path in sandbox.paths)
        age_hours = (time.time() - sandbox.last_used()) / 3600
        parts = [
            *(["VM"] if sandbox.vm_name else []),
            *(["workspace"] if sandbox.workspaces else []),
        ]
        print(
            f"{key}  {' + '.join(parts)}  {size / 1e9:.2f} GB  unused for {age_hours:.0f}h"
        )
        if args.delete:
            try:
                sandbox.delete()
            except (OSError, subprocess.CalledProcessError) as e:
                print(f"{key}  failed: {e}", file=sys.stderr)
                failed = True
                continue
        total += size

    count = f"{len(sandboxes) - len(stale)} in use or recent kept"
    if args.delete:
        print(f"Deleted up to {total / 1e9:.1f} GB, {count}")
    else:
        print(f"Would delete {len(stale)}, up to {total / 1e9:.1f} GB, {count}")
        if stale:
            print("Run again with --delete to delete them")
    if failed:
        sys.exit(1)
