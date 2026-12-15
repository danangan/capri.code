import httpx
import pytest

from capri.core.llm import (
    DEFAULT_CONTEXT_WINDOW,
    ContextWindowResolver,
    Endpoint,
    GatewayModel,
    GatewayModels,
    GatewayNotRunningError,
    LLMUnavailableError,
)
from capri.core.llm import context_window as module
from capri.core.llm.context_window import detect_context_windows
from capri.core.settings.dto import AgentConfig

URL, KEY = "http://llm/v1", "k"


def detect(responses: dict[str, object]) -> dict[str, int]:
    """Detects from a server that answers these paths with JSON, and others with 404."""
    seen = []

    def handle(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer k"
        seen.append(request.url.path)
        if request.url.path in responses:
            return httpx.Response(200, json=responses[request.url.path])
        return httpx.Response(404)

    windows = detect_context_windows(URL, KEY, httpx.MockTransport(handle))
    assert seen == ["/v1/models", "/api/ps", "/api/v0/models", "/props"]
    return windows


def test_openai_compatible_servers_that_add_the_window():
    models = {
        "data": [
            {"id": "vllm-model", "max_model_len": 131_072},
            {"id": "openrouter-model", "context_length": 200_000},
            {"id": "plain-model"},
        ]
    }
    assert detect({"/v1/models": models}) == {
        "vllm-model": 131_072,
        "openrouter-model": 200_000,
    }


def test_only_the_window_a_model_is_loaded_with_counts():
    ollama = {
        "models": [{"name": "qwen3:8b", "model": "qwen3:8b", "context_length": 8_192}]
    }
    lm_studio = {
        "data": [
            {
                "id": "loaded",
                "loaded_context_length": 4_096,
                "max_context_length": 131_072,
            },
            {"id": "not-loaded", "max_context_length": 131_072},
        ]
    }
    assert detect({"/api/ps": ollama, "/api/v0/models": lm_studio}) == {
        "qwen3:8b": 8_192,
        "loaded": 4_096,
    }


def test_llama_cpp_has_one_window_for_every_model():
    props = {"default_generation_settings": {"n_ctx": 16_384}}
    assert detect({"/props": props}) == {"*": 16_384}


@pytest.mark.parametrize(
    "models",
    [
        {"data": [{"id": "m", "max_model_len": 0}]},
        {"data": [{"id": "m", "max_model_len": True}]},
        {"data": [{"id": "m", "max_model_len": "4096"}]},
        {"data": [{"max_model_len": 4_096}]},
        {"data": "nope"},
        [],
    ],
)
def test_unexpected_values_are_ignored(models):
    assert detect({"/v1/models": models}) == {}


def test_an_unreachable_server_reports_nothing():
    def fail(request):
        raise httpx.ConnectError("down")

    assert detect_context_windows(URL, KEY, httpx.MockTransport(fail)) == {}


def resolver(models, overrides=None, monkeypatch=None, endpoint=None):
    """Resolves with a gateway that lists `models` (id -> window), or fails if it is
    an exception."""
    calls = []
    endpoint = endpoint or Endpoint(url="http://gateway/v1", token="t")

    def get_endpoint():
        if isinstance(endpoint, Exception):
            raise endpoint
        return endpoint

    def list_models(at, timeout):
        calls.append(at.url)
        if isinstance(models, Exception):
            raise models
        data = [
            GatewayModel(id=id, owned_by="p", context_length=window)
            for id, window in models.items()
        ]
        return GatewayModels(data=data)

    monkeypatch.setattr(module, "list_gateway_models", list_models)
    return ContextWindowResolver(get_endpoint, lambda: overrides or {}), calls


def test_a_setting_wins_over_the_provider_then_the_default(monkeypatch):
    windows, _ = resolver(
        {"p/a": 8_192, "p/b": 4_096, "p/c": 0},
        overrides={"p/a": 65_536},
        monkeypatch=monkeypatch,
    )
    assert windows.get("p/a") == 65_536
    assert windows.get("p/b") == 4_096
    assert windows.get("p/c") == DEFAULT_CONTEXT_WINDOW
    assert windows.detected() == {"p/a": 8_192, "p/b": 4_096}


def test_detection_is_cached_per_gateway(monkeypatch):
    endpoint = Endpoint(url="http://gateway/v1", token="t")
    windows, calls = resolver(
        {"p/a": 8_192}, monkeypatch=monkeypatch, endpoint=endpoint
    )
    windows.get("p/a")
    windows.get("p/b")
    endpoint.url = "http://other/v1"
    windows.get("p/a")
    assert calls == ["http://gateway/v1", "http://other/v1"]


def test_the_cache_expires(monkeypatch):
    monkeypatch.setattr(module, "CACHE_SECONDS", -1)
    windows, calls = resolver({"p/a": 8_192}, monkeypatch=monkeypatch)
    windows.get("p/a")
    windows.get("p/a")
    assert len(calls) == 2


def test_without_a_gateway_the_default_is_used(monkeypatch):
    windows, calls = resolver(
        {"p/a": 8_192},
        monkeypatch=monkeypatch,
        endpoint=GatewayNotRunningError("not running"),
    )
    assert windows.get("p/a") == DEFAULT_CONTEXT_WINDOW
    assert calls == []


def test_an_unreachable_gateway_reports_nothing(monkeypatch):
    windows, _ = resolver(LLMUnavailableError("down"), monkeypatch=monkeypatch)
    assert windows.detected() == {}
    assert windows.get("p/a") == DEFAULT_CONTEXT_WINDOW


def test_windows_are_saved_and_listed(client, user_config_store, monkeypatch):
    update = {"default_model": None, "context_windows": {"model-a": 65_536}}
    assert client.put("/config/agent", json=update).status_code == 204
    assert user_config_store.get().agent == AgentConfig(
        context_windows={"model-a": 65_536}
    )

    monkeypatch.setattr(
        ContextWindowResolver, "detected", lambda self: {"model-b": 8_192}
    )
    assert client.get("/models/context-windows").json() == {
        "detected": {"model-b": 8_192},
        "default": DEFAULT_CONTEXT_WINDOW,
    }


@pytest.mark.parametrize("windows", [{"model-a": 0}, {"model-a": -1}, {" ": 4_096}])
def test_invalid_windows_are_refused(client, windows):
    update = {"default_model": None, "context_windows": windows}
    assert client.put("/config/agent", json=update).status_code == 422
