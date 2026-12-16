"""Ported from backend-go's sandbox lima_test.go, workspace_test.go, provider_test.go
and cleanup_test.go."""

import os
import shutil
import time

import pytest

from capri.core.agent_secret.dto import SecretEnv
from capri.core.sandbox import provider as provider_module
from capri.core.sandbox.cleanup import find_workspaces, stale_keys
from capri.core.sandbox.lima import LimaSandboxProvider, workspace_root
from capri.core.sandbox.secrets import prelude, with_secrets
from capri.core.sandbox.workspace import WorkspaceSandboxProvider

SECRETS = [
    SecretEnv("OPENAI_API_KEY", "sk-test-value"),
    SecretEnv("QUOTED", "it's a test"),
]


def test_with_secrets_leaves_the_values_out_of_the_command():
    # The command line is visible in ps, the stdin it reads the secrets from isn't
    command = with_secrets(SECRETS, "make test")
    assert "sk-test-value" not in command and "it's" not in command
    assert command.endswith("make test")


def test_with_secrets_leaves_a_command_alone_without_secrets():
    assert with_secrets([], "make test") == "make test"


def test_prelude_quotes_values_the_shell_keeps_intact():
    got = prelude(SECRETS)
    assert "export OPENAI_API_KEY='sk-test-value'" in got
    assert "export QUOTED='it'\\''s a test'" in got


@pytest.fixture
def lima(monkeypatch, tmp_path):
    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}")
    return LimaSandboxProvider(tmp_path, "capri-sandbox")


def test_set_secret_env_sorts_them_and_keeps_a_copy(lima):
    secrets = [SecretEnv("B", "2"), SecretEnv("A", "1")]
    lima.set_secret_env(secrets)
    secrets[0] = SecretEnv("B", "changed")
    got = prelude(lima._secrets)
    assert "changed" not in got
    assert got.index("export A=") < got.index("export B=")


def test_prelude_skips_invalid_secret_names():
    names = ["GOOD_NAME", "BAD-NAME", "9BAD", "ALSO BAD", "$(evil)", "", "ALSO_GOOD_2"]
    got = prelude([SecretEnv(name, "ok") for name in names])
    for bad in ("BAD-NAME", "9BAD", "ALSO BAD", "evil"):
        assert bad not in got
    assert "export GOOD_NAME='ok'" in got and "export ALSO_GOOD_2='ok'" in got
    for line in got.strip().split("\n"):
        assert not line.startswith(("export =", "export '"))


def test_prelude_skips_all_invalid_names():
    assert prelude([SecretEnv("bad-name", "x"), SecretEnv("1bad", "y")]) == ""


def fake_limactl(tmp_path, monkeypatch):
    script = tmp_path / "limactl"
    script.write_text(
        "#!/bin/sh\n"
        f"printf '%s\\n' \"$@\" > {tmp_path}/args.txt\n"
        f"cat > {tmp_path}/stdin.txt\n"
        "echo out ghp-topsecret persisted-secret\n"
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")


def test_run_command_passes_secrets_via_stdin_not_argv(tmp_path, monkeypatch):
    fake_limactl(tmp_path, monkeypatch)
    lima = LimaSandboxProvider(tmp_path, "capri-sandbox")
    lima.set_secret_env([SecretEnv("PERSISTED", "persisted-secret")])
    result = lima.run_command(
        "task1234567890ab", "echo hello", [SecretEnv("GH_TOKEN", "ghp-topsecret")]
    )
    assert result.returncode == 0
    argv = (tmp_path / "args.txt").read_text()
    stdin = (tmp_path / "stdin.txt").read_text()
    for secret in ("ghp-topsecret", "persisted-secret"):
        assert secret not in argv
        assert secret in stdin
        # Redacted before the output goes anywhere
        assert secret not in result.stdout
    assert "echo hello" in argv


@pytest.mark.parametrize("provider", ["lima", "workspace"])
def test_a_command_with_a_secret_value_in_it_is_refused(provider, tmp_path, lima):
    if provider == "workspace":
        sandbox = WorkspaceSandboxProvider(tmp_path)
        sandbox.create("task")
    else:
        sandbox = lima
    result = sandbox.run_command(
        "task", "echo ghp-topsecret", [SecretEnv("GH_TOKEN", "ghp-topsecret")]
    )
    assert result.returncode == 1
    assert result.stderr == (
        "refused: command contains a secret value (GH_TOKEN);"
        " pass secrets via sandbox environment instead"
    )


def test_workspace_commands_get_their_own_secrets_and_never_print_them(tmp_path):
    sandbox = WorkspaceSandboxProvider(tmp_path)
    sandbox.create("task")
    result = sandbox.run_command(
        "task",
        'test "$GH_TOKEN" = "ghp-$SUFFIX" && echo "$GH_TOKEN"',
        [SecretEnv("GH_TOKEN", "ghp-x"), SecretEnv("SUFFIX", "x")],
    )
    assert result.returncode == 0
    assert "ghp-x" not in result.stdout
    # Only for that command
    assert sandbox.run_command("task", 'echo "[$GH_TOKEN]"').stdout == "[]\n"


def test_workspace_env_passes_only_expected_variables(tmp_path, monkeypatch):
    allowed = {
        "HOME": "/home/test",
        "USER": "tester",
        "LOGNAME": "tester",
        "SHELL": "/bin/bash",
        "TMPDIR": "/tmp",
        "LANG": "en_US.UTF-8",
        "LC_ALL": "en_US.UTF-8",
        "LC_CTYPE": "en_US.UTF-8",
        "TERM": "xterm-256color",
        "PATH": "/custom/bin:/usr/bin",
    }
    forbidden = {
        "OPENAI_API_KEY": "sk-secret",
        "GITHUB_TOKEN": "ghp-secret",
        "CAPRI_API_TOKEN": "api-secret",
        "AWS_SECRET_ACCESS_KEY": "aws-secret",
        "DATABASE_URL": "postgres://secret",
    }
    monkeypatch.setattr(os, "environ", allowed | forbidden)
    env = WorkspaceSandboxProvider(tmp_path)._env()
    assert env == allowed | {
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CEILING_DIRECTORIES": str(tmp_path),
    }


def test_workspace_env_defaults_path_when_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "environ", {})
    assert WorkspaceSandboxProvider(tmp_path)._env()["PATH"] == "/usr/bin:/bin"


class Failing:
    def __init__(self, discard=None, stop=None):
        self._discard, self._stop = discard, stop

    def discard(self, id):
        if self._discard:
            raise self._discard

    def stop(self, id):
        if self._stop:
            raise self._stop


@pytest.fixture
def hooks(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}")

    def use(provider):
        monkeypatch.setattr(provider_module, "_lima", provider)

    return use


def boom():
    raise RuntimeError("boom")


def test_discard_sandbox_logs_a_create_error(hooks, caplog):
    hooks(boom)
    provider_module.discard_sandbox("abc123")
    assert "Failed to create the sandbox provider for discard" in caplog.text
    assert "boom" in caplog.text and "abc123" in caplog.text


def test_discard_sandbox_logs_a_discard_error(hooks, caplog):
    hooks(lambda: Failing(discard=RuntimeError("cannot discard")))
    provider_module.discard_sandbox("abc123")
    assert "Failed to discard the sandbox" in caplog.text
    assert "cannot discard" in caplog.text and "abc123" in caplog.text


def test_stop_sandbox_logs_a_stop_error(hooks, caplog):
    hooks(lambda: Failing(stop=RuntimeError("cannot stop")))
    provider_module.stop_sandbox("abc123")
    assert "Failed to stop the sandbox" in caplog.text
    assert "cannot stop" in caplog.text and "abc123" in caplog.text


def test_stop_sandbox_logs_a_create_error(hooks, caplog):
    hooks(boom)
    provider_module.stop_sandbox("abc123")
    assert "Failed to create the sandbox provider for stop" in caplog.text
    assert "boom" in caplog.text


def test_delete_sandbox_logs_a_remove_error(monkeypatch, caplog, tmp_path):
    monkeypatch.setattr(shutil, "which", lambda name: None)

    def fail(path):
        raise PermissionError("perm denied")

    monkeypatch.setattr(shutil, "rmtree", fail)
    provider_module.delete_sandbox("abc123")
    assert "Failed to delete the sandbox workspace" in caplog.text
    assert "perm denied" in caplog.text and "abc123" in caplog.text


def test_delete_sandbox_removes_the_workspace(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    workspace = workspace_root() / "deadbeef"
    workspace.mkdir(parents=True)
    (workspace / "file.txt").write_text("x")
    provider_module.delete_sandbox("deadbeef")
    assert not workspace.exists()


def make_folder(root, name, hours):
    path = root / name
    path.mkdir(parents=True)
    used = time.time() - hours * 3600
    os.utime(path, (used, used))


def test_only_unused_stopped_sandboxes_are_stale(tmp_path):
    for letter, hours in [("a", 48), ("b", 48), ("c", 1 / 60), ("d", 48), ("e", 48)]:
        make_folder(
            tmp_path,
            f"{letter * 8}-{letter * 4}-{letter * 4}-{letter * 4}-{letter * 12}",
            hours,
        )
    # The folders alone, then the VM states the test wants, so it doesn't need limactl
    sandboxes = find_workspaces(tmp_path)
    sandboxes["aaaaaaaa-aaa"].vm_status = "Stopped"
    sandboxes["bbbbbbbb-bbb"].vm_status = "Running"
    sandboxes["cccccccc-ccc"].vm_status = "Stopped"
    sandboxes["dddddddd-ddd"].vm_status = "Stopped"
    sandboxes["eeeeeeee-eee"].vm_status = ""
    cutoff = time.time() - 24 * 3600
    assert stale_keys(sandboxes, {"dddddddd-ddd"}, cutoff) == [
        "aaaaaaaa-aaa",
        "eeeeeeee-eee",
    ]


def test_a_recently_used_folder_is_not_stale(tmp_path):
    # Even if its VM is gone: the work may have only just ended
    make_folder(tmp_path, "11111111-1111-1111-1111-111111111111", 2)
    cutoff = time.time() - 24 * 3600
    assert stale_keys(find_workspaces(tmp_path), set(), cutoff) == []
