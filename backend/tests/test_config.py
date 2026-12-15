from pathlib import Path

import pytest

from capri.core.config import Config
from capri.core.sandbox import base_vm
from capri.core.sandbox.lima import LimaSandboxProvider, vm_prefix, workspace_root


def test_data_dir_defaults_to_capri_in_home(monkeypatch, tmp_path):
    monkeypatch.delenv("CAPRI_DATA_DIR", raising=False)
    monkeypatch.delenv("CAPRI_GO_DATABASE_PATH", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert Config().data_dir == tmp_path / ".capri"
    assert Config().database_path == tmp_path / ".capri" / "data" / "capri-go.db"
    assert workspace_root() == tmp_path / ".capri" / "sandbox"
    assert vm_prefix() == "capri-sandbox"
    assert base_vm.prefix() == "capri-base"


def test_capri_data_dir_moves_everything_the_dev_app_stores(monkeypatch, tmp_path):
    """The Tauri shell sets it to ~/.capri-dev in development."""
    data_dir = tmp_path / ".capri-dev"
    monkeypatch.setenv("CAPRI_DATA_DIR", str(data_dir))
    monkeypatch.delenv("CAPRI_GO_DATABASE_PATH", raising=False)
    monkeypatch.setattr("shutil.which", lambda _: "/usr/bin/limactl")
    assert Config().database_path == data_dir / "data" / "capri-go.db"
    assert workspace_root() == data_dir / "sandbox"
    assert vm_prefix() == "capri-dev-sandbox"
    assert base_vm.prefix() == "capri-dev-base"
    assert LimaSandboxProvider()._name("0123456789abcdef") == (
        "capri-dev-sandbox-0123456789ab"
    )


def test_database_path_still_overrides_the_data_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("CAPRI_DATA_DIR", str(tmp_path / ".capri-dev"))
    monkeypatch.setenv("CAPRI_GO_DATABASE_PATH", str(tmp_path / "other.db"))
    assert Config().database_path == tmp_path / "other.db"


@pytest.fixture
def env_file(monkeypatch, tmp_path):
    path = tmp_path / ".env"
    monkeypatch.setitem(Config.model_config, "env_file", path)
    monkeypatch.delenv("CAPRI_MAX_INTERRUPTIONS", raising=False)
    return path


def test_max_interruptions_defaults_to_six(env_file):
    assert Config().max_interruptions == 6


def test_max_interruptions_comes_from_the_env_then_the_file(env_file, monkeypatch):
    env_file.write_text("CAPRI_MAX_INTERRUPTIONS=9\n")
    monkeypatch.setenv("CAPRI_MAX_INTERRUPTIONS", "")
    assert Config().max_interruptions == 9
    monkeypatch.setenv("CAPRI_MAX_INTERRUPTIONS", "2")
    assert Config().max_interruptions == 2


@pytest.mark.parametrize(("value", "expected"), [("0", 0), ("-1", 6), ("many", 6)])
def test_max_interruptions_zero_disables_the_limit(
    env_file, monkeypatch, value, expected
):
    monkeypatch.setenv("CAPRI_MAX_INTERRUPTIONS", value)
    assert Config().max_interruptions == expected


def test_allowed_hosts_are_comma_separated(env_file, monkeypatch):
    monkeypatch.setenv("CAPRI_ALLOWED_HOSTS", " example.com, ,localhost")
    assert Config().allowed_hosts == ["example.com", "localhost"]
