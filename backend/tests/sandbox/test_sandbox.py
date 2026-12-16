import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from capri.core.agent.task import TaskAgent
from capri.core.llm import Endpoint
from capri.core.sandbox.lima import GUEST_WORKSPACE_DIR, LimaSandboxProvider
from capri.core.sandbox.provider import create_sandbox_provider, delete_sandbox
from capri.core.sandbox.workspace import WorkspaceSandboxProvider
from capri.core.settings.dto import SandboxConfig


@pytest.fixture
def root(tmp_path):
    return tmp_path / ".capri"


@pytest.fixture
def provider(root):
    provider = WorkspaceSandboxProvider(root)
    provider.create("task")
    return provider


def test_default_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    WorkspaceSandboxProvider().create("task")
    assert (tmp_path / ".capri" / "sandbox" / "task").is_dir()


def test_commands_run_in_the_task_folder_which_is_kept(provider, root):
    result = provider.run_command(
        "task", "pwd -P; echo hi > file; echo err >&2; exit 3"
    )
    assert Path(result.stdout.strip()) == (root / "task").resolve()
    assert (result.returncode, result.stderr) == (3, "err\n")

    provider.create("task")
    provider.stop("task")
    assert (root / "task" / "file").read_text() == "hi\n"


def test_command_before_create_fails_without_raising(root):
    result = WorkspaceSandboxProvider(root).run_command("task", "echo hi")
    assert (result.returncode, result.stderr) == (1, "Create the sandbox first")


def test_commands_get_no_input_and_can_print_any_bytes(provider):
    result = provider.run_command("task", r"cat; printf '\xff'")
    assert (result.returncode, result.stdout) == (0, "�")


def test_commands_do_not_get_the_workers_secrets_or_venv(provider, monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "worker-secret")
    venv_bin = str(Path(sys.prefix) / "bin")
    monkeypatch.setenv("PATH", venv_bin + os.pathsep + os.environ["PATH"])
    env = provider.run_command("task", "env").stdout
    assert "worker-secret" not in env
    path = next(line for line in env.splitlines() if line.startswith("PATH="))
    assert venv_bin not in path.removeprefix("PATH=").split(os.pathsep)


def test_git_ignores_user_config_and_parent_repos(provider, root, monkeypatch):
    home = root.parent
    monkeypatch.setenv("HOME", str(home))
    (home / ".gitconfig").write_text("[user]\n\tname = Real User\n")
    subprocess.run(["git", "init", "-q", str(home)], check=True)

    assert provider.run_command("task", "git config user.name").stdout == ""
    assert provider.run_command("task", "git config credential.helper").stdout == ""
    assert provider.run_command("task", "git rev-parse --git-dir").returncode != 0
    assert provider.run_command("task", "git init -q . && git status").returncode == 0


def test_setting_selects_the_provider(user_config_store, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}")
    selected = [create_sandbox_provider(user_config_store)]
    for enabled in (False, True):
        user_config_store.save_sandbox(SandboxConfig(enabled=enabled))
        selected.append(create_sandbox_provider(user_config_store))
    assert [type(p) for p in selected] == [
        LimaSandboxProvider,
        WorkspaceSandboxProvider,
        LimaSandboxProvider,
    ]


def test_never_falls_back_to_this_computer_without_lima(user_config_store, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match="Lima is not installed"):
        create_sandbox_provider(user_config_store)

    user_config_store.save_sandbox(SandboxConfig(enabled=False))
    assert isinstance(
        create_sandbox_provider(user_config_store), WorkspaceSandboxProvider
    )


def test_agent_uses_its_provider_and_adds_its_instructions(monkeypatch, root):
    prompts = []

    class FakeModel(GenericFakeChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

        def _generate(self, messages, *args, **kwargs):
            prompts.append(messages[0].text)
            return super()._generate(messages, *args, **kwargs)

    def tool_call(name, args):
        return AIMessage("", tool_calls=[{"name": name, "args": args, "id": name}])

    replies = [
        tool_call("run_command", {"command": "echo hi > file"}),
        AIMessage("done"),
    ]
    monkeypatch.setattr(
        "capri.core.agent.task.create_chat_model",
        lambda *args, **kwargs: FakeModel(messages=iter(replies)),
    )
    agent = TaskAgent(
        "task-id",
        "task",
        "model",
        ["owner/repo"],
        "Fix",
        endpoint=Endpoint(url="http://localhost", token="x"),
        context_window=32_768,
        git_helper=None,  # ty: ignore[invalid-argument-type]
        sandbox_provider=WorkspaceSandboxProvider(root),
    )
    assert list(agent.start())[-1]["content"] == "done"
    assert (root / "task" / "file").read_text() == "hi\n"
    assert all(WorkspaceSandboxProvider.instructions in p for p in prompts)


def test_sandbox_setting_api(client, user_config_store):
    # As in backend-go, which decodes a missing field as false
    assert client.put("/config/sandbox", json={"enabled": "maybe"}).status_code == 422
    assert client.put("/config/sandbox", json={"enabled": False}).status_code == 204
    assert client.get("/config").json()["sandbox"] == {"enabled": False}
    assert not user_config_store.get().sandbox.enabled


def test_other_host_names_are_rejected(client, user_config_store):
    response = client.put(
        "/config/sandbox",
        json={"enabled": False},
        headers={"Host": "attacker.example:8000"},
    )
    assert response.status_code == 400
    assert user_config_store.get().sandbox.enabled


def test_lima_runs_commands_as_root_in_the_task_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}")
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(subprocess, "run", run)
    LimaSandboxProvider(workspace_dir=str(tmp_path)).run_command("task", "echo $HOME")
    assert calls == [
        [
            "limactl",
            "shell",
            f"--workdir={GUEST_WORKSPACE_DIR}/task",
            "capri-sandbox-task",
            *("sudo", "--set-home", "bash", "-lc", "echo $HOME"),
        ]
    ]


@pytest.mark.parametrize(
    "status, stopped", [("Running", True), ("Stopped", False), (None, False)]
)
def test_lima_stop_keeps_the_vm_and_only_stops_a_running_one(
    monkeypatch, status, stopped
):
    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}")
    calls = []

    def run(args, **kwargs):
        calls.append(args[1])
        vms = [{"name": "capri-sandbox-task", "status": status}] if status else []
        output = "".join(json.dumps(vm) + "\n" for vm in vms)
        return subprocess.CompletedProcess(args, 0, output, "")

    monkeypatch.setattr(subprocess, "run", run)
    LimaSandboxProvider().stop("task")
    assert calls == ["list", *(["stop"] if stopped else [])]


def test_lima_stop_raises_so_it_is_logged(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}")

    def run(args, **kwargs):
        if args[1] == "list":
            vm = {"name": "capri-sandbox-task", "status": "Running"}
            return subprocess.CompletedProcess(args, 0, json.dumps(vm), "")
        return subprocess.CompletedProcess(args, 1, "", "stuck")

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(RuntimeError, match="stop.*stuck"):
        LimaSandboxProvider().stop("task")


@pytest.fixture
def sandbox_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    folder = tmp_path / ".capri" / "sandbox" / "task"
    folder.mkdir(parents=True)
    (folder / "file").write_text("hi")
    return folder


@pytest.mark.parametrize("has_lima", [False, True])
def test_delete_sandbox_removes_the_vm_and_folder(
    monkeypatch, sandbox_folder, has_lima
):
    monkeypatch.setattr(
        shutil, "which", lambda name: f"/bin/{name}" if has_lima else None
    )
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(subprocess, "run", run)
    delete_sandbox("task")
    assert not sandbox_folder.exists()
    assert (["limactl", "delete", "--force", "capri-sandbox-task"] in calls) == has_lima


def test_delete_sandbox_logs_a_vm_it_cannot_delete_and_still_deletes_the_folder(
    monkeypatch, sandbox_folder, caplog
):
    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda args, **kwargs: subprocess.CompletedProcess(args, 1, "", "stuck"),
    )
    delete_sandbox("task")
    assert "Failed to discard the sandbox task" in caplog.text
    assert "stuck" in caplog.text
    assert not sandbox_folder.exists()


def test_delete_sandbox_without_a_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    delete_sandbox("task")
