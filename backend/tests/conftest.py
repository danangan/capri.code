from collections.abc import Generator
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from fastapi.testclient import TestClient
from langchain.messages import AIMessage
from shared import API_TOKEN, APP_DATA_DIR, DEFAULT_MODEL

from loom_code.core.agent.chat import Done, Step, Token
from loom_code.core.api.api import _create_app as create_app
from loom_code.core.chats.store import ChatStore
from loom_code.core.config import Config
from loom_code.core.db.store import BaseStore
from loom_code.core.git.dto import Repository
from loom_code.core.git.github import GitHubUnavailableError
from loom_code.core.integrations.registry import INTEGRATIONS
from loom_code.core.integrations.service import IntegrationService
from loom_code.core.integrations.store import InstanceStore
from loom_code.core.llm import LLMUnavailableError, pick_default_model
from loom_code.core.settings.store import open_cipher, open_user_config_store
from loom_code.core.skills.dto import ExtractionResult, SkillImportError
from loom_code.core.skills.store import SkillStore
from loom_code.core.tasks.dto import TaskStatus
from loom_code.core.variables.store import VariableStore

collect_ignore = ["evals"]


@pytest.fixture(scope="session", autouse=True)
def test_database_path() -> Generator[Path]:
    """Keeps tests and evals out of the app's DB. Config, including in subprocesses,
    uses this path instead, and opening a DB in the app's default folder fails."""
    open_store = BaseStore.__init__

    def open_test_store(self, path: Path, *args, **kwargs):
        if path.resolve().is_relative_to(APP_DATA_DIR.resolve()):
            raise RuntimeError(f"Tests can't open the app's database: {path}")
        open_store(self, path, *args, **kwargs)

    # Not tmp_path_factory, which would keep the evals' API key after the run
    with TemporaryDirectory(prefix="loom-code-test-") as folder:
        path = Path(folder) / "test.db"
        with pytest.MonkeyPatch.context() as monkeypatch:
            monkeypatch.setenv("DATABASE_PATH", str(path))
            monkeypatch.setattr(BaseStore, "__init__", open_test_store)
            yield path


class FakeTaskStore:
    def __init__(self):
        self.tasks = []
        self.statuses = {}
        self.logs = []
        self.run_pages = []
        self.task_pages = []
        self.updates = {}
        self.disabled = set()

    def create_task(self, task):
        self.tasks.append(task)
        return "task-id"

    def get_task(self, task_id):
        if task_id not in self.statuses:
            return None
        return {
            "id": task_id,
            "status": self.statuses[task_id],
            "disabled": task_id in self.disabled,
        }

    def update_task(self, task_id, task):
        if task_id not in self.statuses:
            return False
        self.updates[task_id] = task
        return True

    def retry_task(self, task_id):
        if task_id in self.disabled or self.statuses.get(task_id) in (
            TaskStatus.RUNNING,
            TaskStatus.CANCELLING,
            TaskStatus.PENDING,
        ):
            return False
        if task_id not in self.statuses:
            return False
        self.statuses[task_id] = TaskStatus.PENDING
        return True

    def set_disabled(self, task_id, disabled):
        """Every fake task is scheduled."""
        if task_id not in self.statuses:
            return False
        (self.disabled.add if disabled else self.disabled.discard)(task_id)
        return True

    def cancel_task(self, task_id):
        if self.statuses.get(task_id) not in (TaskStatus.PENDING, TaskStatus.RUNNING):
            return False
        self.statuses[task_id] = TaskStatus.CANCELLING
        return True

    def delete_task(self, task_id):
        if self.statuses.get(task_id, TaskStatus.RUNNING) == TaskStatus.RUNNING:
            return False
        del self.statuses[task_id]
        return True

    def list_tasks(self, limit, offset, search, status, scheduled):
        self.task_pages.append((limit, offset, search, status, scheduled))
        return {"items": [], "total": 0}

    def get_run(self, run_id):
        return {"id": run_id} if run_id == "run-id" else None

    def list_runs(self, task_id, limit, offset, status=None, order="desc"):
        self.run_pages.append((task_id, limit, offset))
        return {"items": [], "total": 0}

    def get_logs(self, run_id, after):
        return [log for log in self.logs if log["seq"] > after]


class FakeLLMClient:
    error = None
    error_type = LLMUnavailableError
    models = (DEFAULT_MODEL, "model-a", "model-b")

    def list_models(self):
        if self.error:
            raise self.error_type(self.error)
        return list(self.models)

    def get_preferred_model(self):
        return None

    def get_default_model(self):
        return pick_default_model(self.list_models(), self.get_preferred_model())

    def use(self, get_preferred_model):
        self.get_preferred_model = get_preferred_model
        return self


class FakeGitClient:
    error = None

    def list_repositories(self):
        if self.error:
            raise GitHubUnavailableError(self.error)
        return [Repository(full_name="owner/repo", default_branch="master")]


@pytest.fixture
def task_store():
    return FakeTaskStore()


@pytest.fixture
def llm_client():
    return FakeLLMClient()


@pytest.fixture
def git_client():
    return FakeGitClient()


@pytest.fixture
def chat_store(tmp_path):
    return ChatStore(tmp_path / "test.db")


@pytest.fixture
def user_config_store(tmp_path):
    return open_user_config_store(tmp_path / "test.db")


@pytest.fixture
def variable_store(tmp_path):
    return VariableStore(tmp_path / "test.db", open_cipher(tmp_path / "test.db"))


@pytest.fixture
def integration_service(tmp_path, variable_store):
    return IntegrationService(
        INTEGRATIONS, InstanceStore(tmp_path / "test.db"), variable_store
    )


class FakeSkillExtractor:
    error = None

    def __init__(self):
        self.files = []

    def extract(self, files):
        if self.error:
            raise SkillImportError(self.error)
        self.files = files
        return ExtractionResult(skills=[], problems=["other.md: it's empty"])


@pytest.fixture
def skill_store(tmp_path):
    return SkillStore(tmp_path / "test.db")


@pytest.fixture
def skill_extractor():
    return FakeSkillExtractor()


class FakeChatAgent:
    """Replies with `answer`, or raises `error`."""

    answer = "Done"
    title = "A title"
    error: Exception | None = None

    def __init__(self):
        self.calls = []

    def reply(self, messages):
        self.calls.append(messages)
        yield Step("step")
        if self.error:
            raise self.error
        yield Token(self.answer)
        yield Done([*messages, AIMessage(self.answer)])

    def write_title(self, message, reply):
        return self.title

    def close(self):
        pass


@pytest.fixture
def chat_agent(monkeypatch):
    from loom_code.core.chats import service

    agent = FakeChatAgent()
    monkeypatch.setattr(service, "ChatAgent", lambda *args, **kwargs: agent)
    return agent


@pytest.fixture
def client(
    monkeypatch,
    tmp_path,
    task_store,
    skill_extractor,
    llm_client,
    git_client,
    chat_agent,
):
    """The real stores use tmp_path/test.db, like the store fixtures."""
    from loom_code.core.api import api as app

    monkeypatch.setattr(app, "TaskStore", lambda path: task_store)
    # It also has the runs
    monkeypatch.setattr(app, "RunStore", lambda path: task_store)
    monkeypatch.setattr(
        app, "LLMClient", lambda get_llm, get_preferred: llm_client.use(get_preferred)
    )
    monkeypatch.setattr(app, "SkillExtractor", lambda *args: skill_extractor)
    monkeypatch.setattr(app, "GitHubHelper", lambda *args: git_client)
    config = Config(
        database_path=tmp_path / "test.db",
        allowed_hosts=["127.0.0.1"],
        gh_author_name="test",
        gh_author_email="test@example.invalid",
        debug=False,
    )
    with TestClient(
        create_app(config, API_TOKEN),
        base_url="http://127.0.0.1:8000",
        headers={"Authorization": f"Bearer {API_TOKEN}"},
    ) as test_client:
        yield test_client
