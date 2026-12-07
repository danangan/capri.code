import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from loom_code.core.chats.models import ChatRequest
from loom_code.core.chats.store import ChatStore
from loom_code.core.sandbox import cleanup
from loom_code.core.sandbox.lima import VM_PREFIX, WORKSPACE_DIR
from loom_code.core.tasks.models import RunStatus, TaskRequest
from loom_code.core.tasks.run_store import RunStore
from loom_code.core.tasks.store import TaskStore

OLD = 48
RECENT = 2


class Host:
    def __init__(self, home: Path):
        self.workspaces = home / WORKSPACE_DIR
        self.workspaces.mkdir(parents=True)
        self.lima = home / ".lima"
        self.lima.mkdir()
        self.vms: list[dict] = []
        self.deleted: list[str] = []
        self.undeletable: set[str] = set()
        self.database = home / "app.db"
        self.chats = ChatStore(self.database)
        self.tasks = TaskStore(self.database)
        self.runs = RunStore(self.database)

    def start_run(self) -> str:
        self.tasks.create_task(TaskRequest(instruction="Fix", repo="owner/repo"))
        run = self.runs.start_next_run()
        assert run
        return run.id

    def _make(self, path: Path, hours: float) -> Path:
        path.mkdir()
        (path / "file").write_text("x")
        used = time.time() - hours * 3600
        os.utime(path, (used, used))
        return path

    def add_workspace(self, name: str, hours: float = OLD) -> Path:
        return self._make(self.workspaces / name, hours)

    def add_vm(self, name: str, hours: float = OLD, status: str = "Stopped"):
        path = self._make(self.lima / name, hours)
        self.vms.append({"name": name, "dir": str(path), "status": status})

    def run(self, args, **kwargs):
        if args == ["limactl", "list", "--json"]:
            output = "".join(json.dumps(vm) + "\n" for vm in self.vms)
            return subprocess.CompletedProcess(args, 0, stdout=output)
        assert args[:3] == ["limactl", "delete", "--tty=false"]
        assert len(args) == 4
        if args[3] in self.undeletable:
            raise subprocess.CalledProcessError(1, args)
        self.deleted.append(args[3])
        return subprocess.CompletedProcess(args, 0)


@pytest.fixture
def host(tmp_path, monkeypatch):
    host = Host(tmp_path)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    env = {
        "DATABASE_PATH": str(host.database),
        "LLM_MODEL": "model",
        "GH_AUTHOR_NAME": "name",
        "GH_AUTHOR_EMAIL": "email",
        "DEBUG": "false",
    }
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(cleanup.shutil, "which", lambda name: name)
    monkeypatch.setattr(cleanup.subprocess, "run", host.run)
    return host


def run(monkeypatch, *args: str):
    monkeypatch.setattr(sys, "argv", ["cleanup-sandboxes", *args])
    cleanup.main()


def vm_name(task_id: str) -> str:
    return f"{VM_PREFIX}-{task_id[:12]}"


API_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
EVAL_ID = "bbbbbbbbbbbb4bbb8bbbbbbbbbbbbbbb"


def test_previews_by_default(host, monkeypatch, capsys):
    workspace = host.add_workspace(API_ID)
    host.add_vm(vm_name(API_ID))
    run(monkeypatch)
    assert workspace.exists()
    assert host.deleted == []
    assert "Would delete 1" in capsys.readouterr().out


@pytest.mark.parametrize("task_id", [API_ID, EVAL_ID])
def test_deletes_stale_vm_and_workspace(host, monkeypatch, task_id):
    workspace = host.add_workspace(task_id)
    host.add_vm(vm_name(task_id))
    run(monkeypatch, "--delete")
    assert host.deleted == [vm_name(task_id)]
    assert not workspace.exists()


def test_deletes_vm_or_workspace_left_on_its_own(host, monkeypatch):
    workspace = host.add_workspace(API_ID)
    host.add_vm(vm_name(EVAL_ID))
    run(monkeypatch, "--delete")
    assert host.deleted == [vm_name(EVAL_ID)]
    assert not workspace.exists()


@pytest.mark.parametrize(
    ("status", "vm_hours", "workspace_hours"),
    [
        ("Running", OLD, OLD),
        ("Broken", OLD, OLD),
        ("Stopped", RECENT, OLD),
        ("Stopped", OLD, RECENT),
    ],
)
def test_keeps_active_or_recent(host, monkeypatch, status, vm_hours, workspace_hours):
    workspace = host.add_workspace(API_ID, workspace_hours)
    host.add_vm(vm_name(API_ID), vm_hours, status)
    run(monkeypatch, "--delete")
    assert host.deleted == []
    assert workspace.exists()


@pytest.mark.parametrize("has_vm", [False, True])
def test_keeps_chats_and_unfinished_runs(host, monkeypatch, has_vm):
    chat, deleted_chat = [
        host.chats.create_chat(ChatRequest(message="Hi", model="model"))
        for _ in range(2)
    ]
    host.chats.delete_chat(deleted_chat)
    finished = host.start_run()
    host.runs.finish_run(finished, RunStatus.SUCCESS, "done")
    running = host.start_run()
    cancelling = host.start_run()
    task_id = host.runs.get_run_input(cancelling).task_id
    assert host.tasks.cancel_task(task_id)

    folders = {}
    for id in (chat, deleted_chat, finished, running, cancelling):
        folders[id] = host.add_workspace(id)
        if has_vm:
            host.add_vm(vm_name(id))
    run(monkeypatch, "--delete")
    kept = {id for id, folder in folders.items() if folder.exists()}
    assert kept == {chat, running, cancelling}
    removed = {vm_name(deleted_chat), vm_name(finished)}
    assert set(host.deleted) == (removed if has_vm else set())


@pytest.mark.parametrize("content", [None, b"", b"not a database" * 100])
def test_deletes_nothing_if_the_database_cannot_be_read(host, monkeypatch, content):
    workspace = host.add_workspace(API_ID)
    host.add_vm(vm_name(API_ID))
    host.database.unlink()
    if content is not None:
        host.database.write_bytes(content)
    with pytest.raises(SystemExit) as e:
        run(monkeypatch, "--delete")
    assert e.value.code not in (None, 0)
    assert workspace.exists()
    assert host.deleted == []
    # It doesn't create or change it
    actual = host.database.read_bytes() if host.database.exists() else None
    assert actual == content


def test_ignores_anything_not_named_like_a_sandbox(host, monkeypatch, tmp_path):
    other = host.add_workspace("netcheck0000")
    target = tmp_path / "target"
    target.mkdir()
    link = host.workspaces / EVAL_ID
    link.symlink_to(target)
    for name in ("default", f"{VM_PREFIX}-mine", f"my-{vm_name(API_ID)}"):
        host.add_vm(name)
    run(monkeypatch, "--delete")
    assert host.deleted == []
    assert other.exists() and link.is_symlink() and target.exists()


def test_failed_vm_delete_keeps_its_workspace_and_continues(host, monkeypatch):
    kept = host.add_workspace(EVAL_ID)
    host.add_vm(vm_name(EVAL_ID))
    removed = host.add_workspace(API_ID)
    host.add_vm(vm_name(API_ID))
    host.undeletable.add(vm_name(EVAL_ID))
    with pytest.raises(SystemExit, match="1"):
        run(monkeypatch, "--delete")
    assert kept.exists()
    assert not removed.exists()


def test_hours_changes_the_cutoff(host, monkeypatch):
    workspace = host.add_workspace(API_ID, RECENT)
    run(monkeypatch, "--delete", "--hours", "1")
    assert not workspace.exists()


@pytest.mark.parametrize("hours", ["0", "-1", "nan"])
def test_rejects_unsafe_hours(host, monkeypatch, hours):
    workspace = host.add_workspace(API_ID)
    with pytest.raises(SystemExit):
        run(monkeypatch, "--delete", f"--hours={hours}")
    assert workspace.exists()
