import logging
import threading
import time
from collections.abc import Callable

import httpx

from .errors import LLMUnavailableError
from .gateway import Endpoint, list_gateway_models

logger = logging.getLogger(__name__)

DEFAULT_CONTEXT_WINDOW = 200_000
"""Used when neither Settings nor the LLM provider gives a model's window."""
PROBE_TIMEOUT_SECONDS = 3
CACHE_SECONDS = 60
"""Servers load and unload models, which changes what they report."""


def detect_context_windows(
    api_url: str, api_key: str, transport: httpx.BaseTransport | None = None
) -> dict[str, int]:
    """The windows an upstream server reports, by its own model IDs, with "*" for one
    that applies to every model. Only the window a server runs with counts, not a
    model's trained maximum, which can be far more than fits."""
    base = api_url.rstrip("/")
    # Native endpoints sit next to the OpenAI-compatible /v1
    root = base.removesuffix("/v1")
    headers = {"Authorization": f"Bearer {api_key}"}
    windows: dict[str, int] = {}
    with httpx.Client(
        timeout=PROBE_TIMEOUT_SECONDS, headers=headers, transport=transport
    ) as client:

        def get(url: str) -> object:
            try:
                response = client.get(url)
                response.raise_for_status()
                return response.json()
            except httpx.HTTPError, ValueError:
                return None

        # vLLM and SGLang add max_model_len, OpenRouter adds context_length
        for entry in _entries(get(f"{base}/models"), "data"):
            window = _positive(entry.get("max_model_len")) or _positive(
                entry.get("context_length")
            )
            _add(windows, entry.get("id"), window)
        # Ollama lists only loaded models, with the window they were loaded with
        for entry in _entries(get(f"{root}/api/ps"), "models"):
            window = _positive(entry.get("context_length"))
            _add(windows, entry.get("name"), window)
            _add(windows, entry.get("model"), window)
        # LM Studio: only loaded ones
        for entry in _entries(get(f"{root}/api/v0/models"), "data"):
            _add(
                windows, entry.get("id"), _positive(entry.get("loaded_context_length"))
            )
        # llama.cpp runs one window for the whole server
        props = get(f"{root}/props")
        settings = (
            props.get("default_generation_settings")
            if isinstance(props, dict)
            else None
        )
        if isinstance(settings, dict):
            _add(windows, "*", _positive(settings.get("n_ctx")))
    return windows


def _entries(body: object, key: str) -> list[dict]:
    items = body.get(key) if isinstance(body, dict) else None
    return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []


def _add(windows: dict[str, int], model: object, window: int | None):
    """The first server to report a model wins."""
    if isinstance(model, str) and model and window:
        windows.setdefault(model, window)


def _positive(value: object) -> int | None:
    # bool is an int, but never a window
    if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
        return None
    return int(value)


class ContextWindowResolver:
    """A model's window: the one set in Settings, else the one its provider reports
    through the gateway, else DEFAULT_CONTEXT_WINDOW."""

    def __init__(
        self,
        get_endpoint: Callable[[], Endpoint],
        get_overrides: Callable[[], dict[str, int]],
    ):
        self._get_endpoint = get_endpoint
        self._get_overrides = get_overrides
        self._lock = threading.Lock()
        self._cache: tuple[str, float, dict[str, int]] | None = None

    def detected(self) -> dict[str, int]:
        """What the providers report, by "provider/model" id, cached for
        CACHE_SECONDS. {} if the gateway can't be reached."""
        try:
            endpoint = self._get_endpoint()
        except LLMUnavailableError:
            return {}
        with self._lock:
            cache = self._cache
            if cache and cache[0] == endpoint.url and cache[1] > time.monotonic():
                return cache[2]
        try:
            models = list_gateway_models(endpoint, PROBE_TIMEOUT_SECONDS * 2)
            windows = {m.id: m.context_length for m in models.data if m.context_length}
        except LLMUnavailableError:
            windows = {}
        with self._lock:
            self._cache = (endpoint.url, time.monotonic() + CACHE_SECONDS, windows)
        return windows

    def get(self, model: str) -> int:
        if override := self._get_overrides().get(model):
            return override
        if window := self.detected().get(model):
            return window
        logger.warning(
            "The LLM provider doesn't report the model's context window, so the"
            " default is used. Set it in Settings if that's wrong.",
            extra={"model": model, "context_window": DEFAULT_CONTEXT_WINDOW},
        )
        return DEFAULT_CONTEXT_WINDOW
