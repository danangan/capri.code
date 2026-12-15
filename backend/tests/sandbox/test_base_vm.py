import multiprocessing
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from capri.core.sandbox import base_vm
from capri.core.sandbox.lima import LimaSandboxProvider

# Each VM is a file that contains its status
FAKE_LIMACTL = f"""#!{sys.executable}
import json, os, sys, time
from pathlib import Path

root = Path(os.environ["FAKE_LIMA"])
args = sys.argv[1:]
with (root / "calls").open("a") as calls:
    calls.write(" ".join(args) + "\\n")
command, names = args[0], [a for a in args[1:] if not a.startswith("--")]
vms = root / "vms"
if (root / "fail").exists() and (root / "fail").read_text() == command:
    sys.exit("fake error")
if command == "list" and "--json" in args:
    for vm in sorted(vms.iterdir()):
        print(json.dumps({{"name": vm.name, "status": vm.read_text(), "dir": str(vm)}}))
elif command == "list":
    print("\\n".join(sorted(vm.name for vm in vms.iterdir())))
elif command == "create":
    time.sleep(0.2)
    name = next(a for a in args if a.startswith("--name=")).split("=")[1]
    (vms / name).write_text("Stopped")
elif command in ("start", "stop"):
    (vms / names[0]).write_text("Running" if command == "start" else "Stopped")
elif command == "shell":
    assert (vms / names[0]).read_text() == "Running"
elif command in ("rename", "clone"):
    assert (vms / names[0]).read_text() == "Stopped"
    assert not (vms / names[1]).exists()
    (vms / names[1]).write_text("Stopped")
    if command == "rename":
        (vms / names[0]).unlink()
elif command == "delete":
    (vms / names[0]).unlink(missing_ok=True)
else:
    sys.exit(f"unexpected command: {{command}}")
"""


class FakeLima:
    def __init__(self, root: Path):
        self.root = root
        (root / "vms").mkdir(parents=True)
        (root / "calls").touch()

    def vms(self):
        return {vm.name: vm.read_text() for vm in (self.root / "vms").iterdir()}

    def add(self, name, status="Stopped"):
        (self.root / "vms" / name).write_text(status)

    def fail(self, command):
        (self.root / "fail").write_text(command)

    def calls(self, command):
        lines = (self.root / "calls").read_text().splitlines()
        return [line for line in lines if line.split()[0] == command]


@pytest.fixture
def lima(tmp_path, monkeypatch):
    bin = tmp_path / "bin"
    bin.mkdir()
    (bin / "limactl").write_text(FAKE_LIMACTL)
    (bin / "limactl").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("FAKE_LIMA", str(tmp_path / "lima"))
    return FakeLima(tmp_path / "lima")


def test_base_is_only_built_for_the_first_sandbox(lima):
    provider = LimaSandboxProvider()
    assert lima.vms() == {}

    for id in ("first", "second"):
        provider.create(id)
    base = base_vm.get_base_vm()
    assert lima.vms() == {
        base: "Stopped",
        "capri-sandbox-first": "Running",
        "capri-sandbox-second": "Running",
    }
    assert len(lima.calls("create")) == 1
    # Only its own folder is shared, at a guest path without the host username
    workspace = Path.home() / ".capri/sandbox/second"
    assert lima.calls("clone")[1] == (
        f"clone --tty=false --mount-only={workspace}:w "
        '--set=.mounts[0].mountPoint="/Users/capri/.capri/sandbox/second" '
        f"{base} capri-sandbox-second"
    )

    # Stopping keeps the disk, for the next reply or a retried run
    provider.stop("first")
    provider.discard("second")
    assert lima.vms() == {base: "Stopped", "capri-sandbox-first": "Stopped"}
    provider.stop("first")
    assert len(lima.calls("stop")) == 2  # The base build's and the first sandbox's


def test_a_stopped_sandbox_is_started_again_instead_of_cloned(lima):
    provider = LimaSandboxProvider()
    provider.create("first")
    provider.stop("first")
    provider.create("first")
    provider.create("first")
    assert len(lima.calls("clone")) == 1
    assert lima.vms()["capri-sandbox-first"] == "Running"
    assert len(lima.calls("start")) == 3  # The base build's, the clone's, the restart


def test_processes_that_need_it_at_once_build_it_once(lima):
    with multiprocessing.get_context("spawn").Pool(4) as pool:
        names = pool.starmap(base_vm.get_base_vm, [()] * 4)
    assert len(set(names)) == 1
    assert len(lima.calls("create")) == 1
    assert lima.vms() == {names[0]: "Stopped"}


@pytest.mark.parametrize("command", ["start", "shell", "stop", "rename"])
def test_failed_build_is_not_used_and_can_be_retried(lima, command):
    lima.add("capri-base-old")
    lima.fail(command)
    with pytest.raises(RuntimeError, match="fake error"):
        base_vm.get_base_vm()
    assert lima.vms() == {"capri-base-old": "Stopped"}

    (lima.root / "fail").unlink()
    name = base_vm.get_base_vm()
    assert lima.vms() == {name: "Stopped"}


def test_changed_template_replaces_only_the_old_base(lima, tmp_path, monkeypatch):
    lima.add("capri-sandbox-running", "Running")
    lima.add("someone-elses-vm")
    old = base_vm.get_base_vm()

    template = tmp_path / "base.yaml"
    template.write_text(base_vm.TEMPLATE.read_text() + "# Changed\n")
    monkeypatch.setattr(base_vm, "TEMPLATE", template)
    new = base_vm.get_base_vm()
    assert new != old
    assert lima.vms() == {
        new: "Stopped",
        "capri-sandbox-running": "Running",
        "someone-elses-vm": "Stopped",
    }


def test_leftover_build_is_replaced(lima):
    lima.add(base_vm.building(), "Running")
    name = base_vm.get_base_vm()
    assert lima.vms() == {name: "Stopped"}


def test_discard_deletes_a_leftover_build_but_not_an_active_one(lima):
    lima.add(base_vm.building(), "Running")
    script = (
        "from capri.core.sandbox import base_vm\n"
        "with base_vm._lock(wait=True):\n"
        "    print('locked', flush=True)\n"
        "    input()\n"
    )
    with subprocess.Popen(
        [sys.executable, "-c", script],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as builder:
        assert builder.stdout and builder.stdout.readline() == "locked\n"
        LimaSandboxProvider().discard("run")
        assert base_vm.building() in lima.vms()
        # Like cancelling a run, which kills it
        builder.kill()

    LimaSandboxProvider().discard("run")
    assert lima.vms() == {}


def test_template_shares_no_folders_and_verifies_downloads():
    template = base_vm.TEMPLATE.read_text()
    assert "\nmounts: []\n" in template
    assert "template:debian" not in re.sub(r"(?m)^\s*#.*$", "", template)
    assert len(re.findall(r"_SHA256=[0-9a-f]{64}\n", template)) == 7
    assert template.count("curl --fail") == 1
