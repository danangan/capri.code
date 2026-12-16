import subprocess
import sys

import pytest
from shared import APP_DATA_DIRS

from capri.core.chats.store import ChatStore
from capri.core.config import Config
from capri.core.db.system_data import SystemDataStore
from capri.core.settings.store import open_user_config_store
from capri.core.tasks.task_store import TaskStore

SETTINGS = {
    "LLM_MODEL": "model",
    "GH_AUTHOR_NAME": "name",
    "GH_AUTHOR_EMAIL": "email",
    "DEBUG": "false",
}


@pytest.fixture
def settings(monkeypatch):
    for name, value in SETTINGS.items():
        monkeypatch.setenv(name, value)


def test_config_uses_the_test_database(settings, test_database_path):
    assert Config().database_path == test_database_path
    assert not any(test_database_path.is_relative_to(d) for d in APP_DATA_DIRS)


def test_subprocesses_use_the_test_database(settings, test_database_path):
    code = "from capri.core.config import Config; print(Config().database_path)"
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == str(test_database_path)


@pytest.mark.parametrize("app_data_dir", sorted(APP_DATA_DIRS))
@pytest.mark.parametrize(
    "open_store", [TaskStore, ChatStore, SystemDataStore, open_user_config_store]
)
def test_tests_cannot_open_the_app_database(open_store, app_data_dir):
    path = app_data_dir / "isolation-test" / ".." / "isolation-test.db"
    with pytest.raises(RuntimeError, match="app's database"):
        open_store(path)
    assert not (app_data_dir / "isolation-test").exists()
    assert not (app_data_dir / "isolation-test.db").exists()
