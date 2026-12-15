import httpx
import pytest

from capri.core import context_window as module
from capri.core.context_window import (
    DEFAULT_CONTEXT_WINDOW,
    ContextWindowResolver,
    detect_context_windows,
)
from capri.core.settings.dto import AgentConfig, LLMConfig
from capri.core.settings.store import NotConfiguredError

LLM = LLMConfig.model_validate({"api_url": "http://llm/v1", "api_key": "k"})


def detect(responses: dict[str, object]) -> dict[str, int]:
    """Detects from a server that answers these paths with JSON, and others with 404."""
    seen = []

    def handle(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer k"
        seen.append(request.url.path)
        if request.url.path in responses:
            return httpx.Response(200, json=responses[request.url.path])
        return httpx.Response(404)

    windows = detect_context_windows(LLM, httpx.MockTransport(handle))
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

    assert detect_context_windows(LLM, httpx.MockTransport(fail)) == {}


def resolver(detected, overrides=None, llm=LLM):
    calls = []

    def get_llm():
        if llm is None:
            raise NotConfiguredError("no LLM")
        return llm

    def fake_detect(config):
        calls.append(config.api_url)
        return detected

    resolver = ContextWindowResolver(get_llm, lambda: overrides or {}, fake_detect)
    return resolver, calls


def test_a_setting_wins_over_the_server_then_the_default():
    windows, _ = resolver({"a": 8_192, "b": 4_096}, overrides={"a": 65_536})
    assert windows.get("a") == 65_536
    assert windows.get("b") == 4_096
    assert windows.get("c") == DEFAULT_CONTEXT_WINDOW


def test_a_server_wide_window_applies_to_unlisted_models():
    windows, _ = resolver({"*": 16_384, "a": 8_192})
    assert (windows.get("a"), windows.get("b")) == (8_192, 16_384)


def test_detection_is_cached_per_server():
    llm = LLM.model_copy()
    windows, calls = resolver({"a": 8_192}, llm=llm)
    windows.get("a")
    windows.get("b")
    llm.api_url = "http://other/v1"
    windows.get("a")
    assert calls == ["http://llm/v1", "http://other/v1"]


def test_the_cache_expires(monkeypatch):
    monkeypatch.setattr(module, "CACHE_SECONDS", -1)
    windows, calls = resolver({"a": 8_192})
    windows.get("a")
    windows.get("a")
    assert len(calls) == 2


def test_without_an_llm_server_the_default_is_used():
    windows, calls = resolver({"a": 8_192}, llm=None)
    assert windows.get("a") == DEFAULT_CONTEXT_WINDOW
    assert calls == []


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
