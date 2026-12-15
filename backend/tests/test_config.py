from pathlib import Path

from capri.core.config import Config
from capri.core.sandbox import base_vm
from capri.core.sandbox.lima import LimaSandboxProvider, vm_prefix, workspace_root


def test_data_dir_defaults_to_capri_in_home(monkeypatch, tmp_path):
    monkeypatch.delenv("CAPRI_DATA_DIR", raising=False)
    monkeypatch.delenv("DATABASE_PATH", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert Config().data_dir == tmp_path / ".capri"
    assert Config().database_path == tmp_path / ".capri" / "data" / "capri.db"
    assert workspace_root() == tmp_path / ".capri" / "sandbox"
    assert vm_prefix() == "capri-sandbox"
    assert base_vm.prefix() == "capri-base"


def test_capri_data_dir_moves_everything_the_dev_app_stores(monkeypatch, tmp_path):
    """The Tauri shell sets it to ~/.capri-dev in development."""
    data_dir = tmp_path / ".capri-dev"
    monkeypatch.setenv("CAPRI_DATA_DIR", str(data_dir))
    monkeypatch.delenv("DATABASE_PATH", raising=False)
    monkeypatch.setattr("shutil.which", lambda _: "/usr/bin/limactl")
    assert Config().database_path == data_dir / "data" / "capri.db"
    assert workspace_root() == data_dir / "sandbox"
    assert vm_prefix() == "capri-dev-sandbox"
    assert base_vm.prefix() == "capri-dev-base"
    assert LimaSandboxProvider()._name("0123456789abcdef") == (
        "capri-dev-sandbox-0123456789ab"
    )


def test_database_path_still_overrides_the_data_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("CAPRI_DATA_DIR", str(tmp_path / ".capri-dev"))
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "other.db"))
    assert Config().database_path == tmp_path / "other.db"
