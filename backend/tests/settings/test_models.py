import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest
from shared import DEFAULT_MODEL

from capri.core.agent.task import TaskAgent
from capri.core.llm import (
    LLMClient,
    LLMNotConfiguredError,
    LLMUnavailableError,
    pick_default_model,
)
from capri.core.sandbox.workspace import WorkspaceSandboxProvider
from capri.core.settings.dto import LLMConfig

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


def test_the_preferred_model_is_the_default_while_it_is_listed():
    assert pick_default_model(["b", "a"], "a") == "a"
    assert pick_default_model(["b", "a"], "gone") == "b"


def test_the_saved_default_model_is_the_default(client):
    assert (
        client.put("/config/agent", json={"default_model": "model-b"}).status_code
        == 204
    )
    assert client.get("/config").json()["agent"] == {
        "default_model": "model-b",
        "context_windows": {},
    }
    assert client.get("/models").json()["default"] == "model-b"

    assert (
        client.put("/config/agent", json={"default_model": "gone"}).status_code == 204
    )
    assert client.get("/models").json()["default"] == DEFAULT_MODEL

    assert client.put("/config/agent", json={"default_model": ""}).status_code == 422
    assert client.put("/config/agent", json={}).status_code == 204
    assert client.get("/models").json()["default"] == DEFAULT_MODEL


def test_saving_the_default_model_keeps_the_llm_server(client):
    llm = {"api_url": "http://llm/v1", "api_key": "secret"}
    client.put("/config/llm", json=llm)
    client.put("/config/agent", json={"default_model": "model-a"})
    assert client.get("/config").json()["llm"] == {"api_url": "http://llm/v1"}


def test_a_task_needs_a_model(client, task_store):
    assert client.post("/tasks", json=TASK).status_code == 422
    assert client.post("/tasks", json=TASK | {"model": ""}).status_code == 422
    assert task_store.tasks == []
    response = client.post("/tasks", json=TASK | {"model": "model-b"})
    assert (response.status_code, response.json()) == (202, {"id": "task-id"})
    assert task_store.tasks[0].model == "model-b"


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


def test_agent_uses_the_task_model(monkeypatch):
    used = []

    class StopEarly(Exception):
        pass

    def fake_init_chat_model(**kwargs):
        used.append(kwargs["model"])
        raise StopEarly

    monkeypatch.setattr("capri.core.agent.task.init_chat_model", fake_init_chat_model)
    with pytest.raises(StopEarly):
        TaskAgent(
            "id",
            "model-b",
            ["owner/repo"],
            "Fix",
            llm_config=llm_config("http://localhost"),
            context_window=32_768,
            git_helper=None,  # ty: ignore[invalid-argument-type]
            sandbox_provider=WorkspaceSandboxProvider(),
        )
    assert used == ["model-b"]
