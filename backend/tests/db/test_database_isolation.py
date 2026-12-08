import subprocess
import sys

import pytest
from shared import APP_DATA_DIR

from loom_code.core.chats.store import ChatStore
from loom_code.core.config import Config
from loom_code.core.db.system_data import SystemDataStore
from loom_code.core.settings.store import open_user_config_store
from loom_code.core.tasks.task_store import TaskStore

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
    assert not test_database_path.is_relative_to(APP_DATA_DIR)


def test_subprocesses_use_the_test_database(settings, test_database_path):
    code = "from loom_code.core.config import Config; print(Config().database_path)"
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == str(test_database_path)


@pytest.mark.parametrize(
    "open_store", [TaskStore, ChatStore, SystemDataStore, open_user_config_store]
)
def test_tests_cannot_open_the_app_database(open_store):
    path = APP_DATA_DIR / "isolation-test" / ".." / "isolation-test.db"
    with pytest.raises(RuntimeError, match="app's database"):
        open_store(path)
    assert not (APP_DATA_DIR / "isolation-test").exists()
    assert not (APP_DATA_DIR / "isolation-test.db").exists()
