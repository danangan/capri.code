import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest

from loom_code.core.agent.task import TaskAgent
from loom_code.core.llm import (
    LLMClient,
    LLMNotConfiguredError,
    LLMUnavailableError,
    pick_default_model,
)
from loom_code.core.sandbox.workspace import WorkspaceSandboxProvider
from loom_code.core.settings.models import LLMConfig
from loom_code.tests.conftest import DEFAULT_MODEL

TASK = {"instruction": "Fix the bug", "repo": "owner/repo"}


def llm_config(api_url: str) -> LLMConfig:
    return LLMConfig.model_validate({"api_url": api_url, "api_key": "secret"})


@pytest.fixture
def upstream():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.server.request = (self.path, self.headers)
            self.send_response(self.server.status)
            self.send_header("Content-Type", self.server.content_type)
            self.end_headers()
            self.wfile.write(self.server.body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.status = 200
    server.content_type = "application/json"
    server.body = json.dumps({"data": [{"id": "model-a"}, {"id": "model-b"}]}).encode()
    Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def test_list_models(client):
    response = client.get("/models")
    assert response.status_code == 200
    assert response.json() == {
        "default": DEFAULT_MODEL,
        "models": [DEFAULT_MODEL, "model-a", "model-b"],
        "error": None,
        "problem": None,
    }


@pytest.mark.parametrize(("models", "expected"), [(["b", "a"], "b"), ([], None)])
def test_the_default_is_the_first_listed_model(models, expected):
    assert pick_default_model(models) == expected


def test_listed_default_is_the_one_tasks_use(client, llm_client, task_store):
    llm_client.models = ("model-b", "model-a")
    default = client.get("/models").json()["default"]
    assert default == "model-b"

    client.post("/tasks", json=TASK)
    assert task_store.tasks[0].model == default


def test_task_model_is_picked_when_it_runs_if_upstream_is_down(
    client, llm_client, task_store
):
    llm_client.error = "Connection error."
    assert client.post("/tasks", json=TASK).status_code == 202
    assert task_store.tasks[0].model is None


def test_list_models_reports_upstream_failure_without_a_default(client, llm_client):
    llm_client.error = "Connection error."
    response = client.get("/models")
    assert response.status_code == 200
    assert response.json() == {
        "default": None,
        "models": [],
        "error": "Could not list models: Connection error.",
        "problem": "unreachable",
    }


def test_list_models_reports_a_missing_llm_server(client, llm_client):
    llm_client.error = "Set up the LLM server in Settings"
    llm_client.error_type = LLMNotConfiguredError
    assert client.get("/models").json() == {
        "default": None,
        "models": [],
        "error": "Could not list models: Set up the LLM server in Settings",
        "problem": "not_configured",
    }


@pytest.mark.parametrize(
    ("body", "expected"), [({"model": "model-b"}, "model-b"), ({}, DEFAULT_MODEL)]
)
def test_task_model_is_stored(client, task_store, body, expected):
    assert client.post("/tasks", json=TASK | body).status_code == 202
    assert task_store.tasks[0].model == expected


@pytest.mark.parametrize("base_path", ["", "/v1"])
def test_llm_client_lists_upstream_models(upstream, base_path):
    url = f" http://127.0.0.1:{upstream.server_port}{base_path}"
    llm = LLMClient(lambda: llm_config(url))
    assert llm.list_models() == ["model-a", "model-b"]

    request_path, headers = upstream.request
    assert request_path == f"{base_path}/models"
    assert headers["Authorization"] == "Bearer secret"


def test_llm_client_uses_new_settings_without_a_restart(upstream, user_config_store):
    llm = LLMClient(user_config_store.get_llm)
    with pytest.raises(LLMNotConfiguredError, match="Settings"):
        llm.list_models()

    for path in ("/a", "/b"):
        url = f"http://127.0.0.1:{upstream.server_port}{path}"
        user_config_store.save_llm(llm_config(url))
        llm.list_models()
        assert upstream.request[0] == f"{path}/models"


def test_llm_client_wraps_upstream_errors(upstream):
    upstream.status = 500
    llm = LLMClient(lambda: llm_config(f"http://127.0.0.1:{upstream.server_port}"))
    with pytest.raises(LLMUnavailableError):
        llm.list_models()


@pytest.mark.parametrize("content_type", ["text/html", "application/json"])
def test_llm_client_wraps_unexpected_bodies(upstream, content_type):
    upstream.content_type = content_type
    upstream.body = b"<html></html>"
    llm = LLMClient(lambda: llm_config(f"http://127.0.0.1:{upstream.server_port}"))
    with pytest.raises(LLMUnavailableError, match="API URL"):
        llm.list_models()


@pytest.mark.parametrize(
    ("args", "expected"), [(("model-b",), "model-b"), ((), DEFAULT_MODEL)]
)
def test_agent_uses_the_task_model(monkeypatch, args, expected):
    used = []

    class StopEarly(Exception):
        pass

    def fake_init_chat_model(**kwargs):
        used.append(kwargs["model"])
        raise StopEarly

    monkeypatch.setattr(
        "loom_code.core.agent.model.init_chat_model", fake_init_chat_model
    )
    agent = TaskAgent(
        get_llm_config=lambda: llm_config("http://localhost"),
        get_default_model=lambda: DEFAULT_MODEL,
        context_window=32_768,
        git_helper=None,  # ty: ignore[invalid-argument-type]
        get_sandbox_provider=WorkspaceSandboxProvider,
    )
    with pytest.raises(StopEarly):
        agent.start_task("id", "Fix the bug", "owner/repo", *args)
    assert used == [expected]
