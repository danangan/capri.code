import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from loom_code.core.agent.task import TaskAgent
from loom_code.core.sandbox.lima import LimaSandboxProvider
from loom_code.core.sandbox.provider import create_sandbox_provider
from loom_code.core.sandbox.workspace import WorkspaceSandboxProvider
from loom_code.core.settings.models import LLMConfig, SandboxConfig


@pytest.fixture
def root(tmp_path):
    return tmp_path / ".loom-code"


@pytest.fixture
def provider(root):
    provider = WorkspaceSandboxProvider(root)
    provider.create("task")
    return provider


def test_default_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    WorkspaceSandboxProvider().create("task")
    assert (tmp_path / ".loom-code" / "sandbox" / "task").is_dir()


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


def test_agent_keeps_one_provider_per_task_and_adds_its_instructions(monkeypatch, root):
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
        "loom_code.core.agent.model.init_chat_model",
        lambda **kwargs: FakeModel(messages=iter(replies)),
    )
    created = []

    def get_sandbox_provider():
        created.append(WorkspaceSandboxProvider(root))
        return created[-1]

    agent = TaskAgent(
        get_llm_config=lambda: LLMConfig.model_validate(
            {"api_url": "http://localhost", "api_key": "x"}
        ),
        get_default_model=lambda: "model",
        context_window=32_768,
        git_helper=None,  # ty: ignore[invalid-argument-type]
        get_sandbox_provider=get_sandbox_provider,
    )
    assert agent.start_task("task", "Fix", "owner/repo", "main") == "done"
    assert (root / "task" / "file").read_text() == "hi\n"
    assert len(created) == 1
    assert all(WorkspaceSandboxProvider.instructions in p for p in prompts)


def test_sandbox_setting_api(client, user_config_store):
    assert client.put("/config/sandbox", json={}).status_code == 422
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
    monkeypatch.setattr(subprocess, "run", lambda args, **kwargs: calls.append(args))
    LimaSandboxProvider(workspace_dir=str(tmp_path)).run_command("task", "echo $HOME")
    assert calls == [
        [
            "limactl",
            "shell",
            f"--workdir={tmp_path / 'task'}",
            "loom-code-sandbox-task",
            *("sudo", "--set-home", "bash", "-lc", "echo $HOME"),
        ]
    ]


@pytest.mark.parametrize("stop_fails", [False, True])
def test_lima_vm_is_deleted_even_if_it_cannot_be_stopped(monkeypatch, stop_fails):
    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}")
    running = {"loom-code-sandbox-task"}

    def run(args, **kwargs):
        _, command, *options = args
        name = options[-1]
        failed = command == "stop" and stop_fails
        if command == "delete":
            # Without --force, Lima doesn't delete a running VM
            failed = name in running and "--force" not in options
            if not failed:
                vms.discard(name)
        elif command == "stop" and not failed:
            running.discard(name)
        return subprocess.CompletedProcess(args, int(failed), "", "stuck")

    vms = set(running)
    monkeypatch.setattr(subprocess, "run", run)
    provider = LimaSandboxProvider()
    if stop_fails:
        # So that it's logged
        with pytest.raises(RuntimeError, match="stop.*stuck"):
            provider.stop("task")
    else:
        provider.stop("task")
    assert vms == set()
