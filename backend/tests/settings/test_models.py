import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest
from shared import DEFAULT_MODEL

from capri.core.agent.task import TaskAgent
from capri.core.llm import (
    Endpoint,
    LLMClient,
    LLMNotConfiguredError,
    LLMUnavailableError,
    pick_default_model,
)
from capri.core.sandbox.workspace import WorkspaceSandboxProvider

TASK = {"instruction": "Fix the bug", "repo": "owner/repo"}
GATEWAY_MODELS = {
    "object": "list",
    "data": [
        {"id": "p/model-a", "object": "model", "owned_by": "p"},
        {"id": "p/model-b", "object": "model", "owned_by": "p"},
    ],
    "errors": [{"provider": "q", "message": "HTTP 500: down"}],
}


@pytest.fixture
def gateway():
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
    server.body = json.dumps(GATEWAY_MODELS).encode()
    Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def endpoint(gateway) -> Endpoint:
    return Endpoint(url=f"http://127.0.0.1:{gateway.server_port}/v1", token="secret")


def test_list_models(client):
    response = client.get("/models")
    assert response.status_code == 200
    assert response.json() == {
        "default": DEFAULT_MODEL,
        "models": [DEFAULT_MODEL, "model-a", "model-b"],
        "provider_errors": {},
        "error": None,
        "problem": None,
    }


def test_list_models_names_the_providers_it_could_not_reach(client, llm_client):
    llm_client.provider_errors = {"down": "HTTP 500: down"}
    body = client.get("/models").json()
    assert body["models"] == [DEFAULT_MODEL, "model-a", "model-b"]
    assert body["provider_errors"] == {"down": "HTTP 500: down"}
    assert body["problem"] is None


def test_without_any_reachable_provider_the_models_are_unreachable(client, llm_client):
    llm_client.models = ()
    llm_client.provider_errors = {"down": "HTTP 500: down"}
    assert client.get("/models").json() == {
        "default": None,
        "models": [],
        "provider_errors": {"down": "HTTP 500: down"},
        "error": "Could not list models: no LLM provider could be reached",
        "problem": "unreachable",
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


def test_saving_the_default_model_keeps_the_providers(client):
    provider = {"name": "p", "api_url": "http://llm/v1", "api_key": "secret"}
    assert client.post("/config/providers", json=provider).status_code == 201
    client.put("/config/agent", json={"default_model": "p/model-a"})
    assert client.get("/config").json()["providers"] == [
        {"name": "p", "type": "openai", "api_url": "http://llm/v1"}
    ]


def test_a_task_needs_a_model(client, task_store):
    assert client.post("/tasks", json=TASK).status_code == 422
    assert client.post("/tasks", json=TASK | {"model": ""}).status_code == 422
    assert task_store.list_tasks(10, 0)["total"] == 0
    response = client.post("/tasks", json=TASK | {"model": "model-b"})
    assert response.status_code == 202
    assert task_store.get_task(response.json()["id"]).model == "model-b"


def test_list_models_reports_an_unreachable_gateway(client, llm_client):
    llm_client.error = "could not reach the LLM gateway"
    assert client.get("/models").json() == {
        "default": None,
        "models": [],
        "provider_errors": {},
        "error": "Could not list models: could not reach the LLM gateway",
        "problem": "unreachable",
    }


def test_list_models_reports_a_missing_provider(client, llm_client):
    llm_client.error = "Add an LLM provider in Settings"
    llm_client.error_type = LLMNotConfiguredError
    assert client.get("/models").json() == {
        "default": None,
        "models": [],
        "provider_errors": {},
        "error": "Could not list models: Add an LLM provider in Settings",
        "problem": "not_configured",
    }


def test_llm_client_lists_the_gateways_models(gateway):
    llm = LLMClient(lambda: endpoint(gateway), lambda: True)
    models = llm.list_models()
    assert models.ids() == ["p/model-a", "p/model-b"]
    assert [error.provider for error in models.errors] == ["q"]

    request_path, headers = gateway.request
    assert request_path == "/v1/models"
    assert headers["Authorization"] == "Bearer secret"


def test_llm_client_needs_a_provider(gateway):
    llm = LLMClient(lambda: endpoint(gateway), lambda: False)
    with pytest.raises(LLMNotConfiguredError, match="Settings"):
        llm.list_models()


def test_the_default_model_is_the_preferred_one_while_it_is_listed(gateway):
    preferred = "p/model-b"
    llm = LLMClient(lambda: endpoint(gateway), lambda: True, lambda: preferred)
    assert llm.get_default_model() == "p/model-b"
    preferred = "gone"
    assert llm.get_default_model() == "p/model-a"


def test_llm_client_wraps_gateway_errors(gateway):
    gateway.status = 500
    gateway.body = b"broken"
    llm = LLMClient(lambda: endpoint(gateway), lambda: True)
    with pytest.raises(LLMUnavailableError, match="HTTP 500: broken"):
        llm.list_models()


def test_llm_client_wraps_unexpected_bodies(gateway):
    gateway.body = b"<html></html>"
    llm = LLMClient(lambda: endpoint(gateway), lambda: True)
    with pytest.raises(LLMUnavailableError, match="unexpected response"):
        llm.list_models()


def test_agent_uses_the_task_model(monkeypatch):
    used = []

    class StopEarly(Exception):
        pass

    def fake_create_chat_model(endpoint, model, session_id):
        used.append((endpoint.url, model, session_id))
        raise StopEarly

    monkeypatch.setattr(
        "capri.core.agent.task.create_chat_model", fake_create_chat_model
    )
    with pytest.raises(StopEarly):
        TaskAgent(
            "task-id",
            "run-id",
            "p/model-b",
            ["owner/repo"],
            "Fix",
            endpoint=Endpoint(url="http://gateway/v1", token="t"),
            context_window=32_768,
            git_helper=None,  # ty: ignore[invalid-argument-type]
            sandbox_provider=WorkspaceSandboxProvider(),
        )
    assert used == [("http://gateway/v1", "p/model-b", "run-id")]
