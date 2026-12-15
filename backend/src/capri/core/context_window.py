import logging
import threading
import time
from collections.abc import Callable

import httpx

from .settings.dto import LLMConfig
from .settings.store import NotConfiguredError

logger = logging.getLogger(__name__)

# Used when neither Settings nor the LLM server gives a model's window
DEFAULT_CONTEXT_WINDOW = 32_768
PROBE_TIMEOUT_SECONDS = 3
# Servers load and unload models, which changes what they report
CACHE_SECONDS = 60


def detect_context_windows(
    llm: LLMConfig, transport: httpx.BaseTransport | None = None
) -> dict[str, int]:
    """The windows the LLM server reports, by model ID, with "*" for one that applies
    to every model. Only the window a server runs with counts, not a model's trained
    maximum, which can be far more than fits. A server that reports none gives {}."""
    base = llm.api_url.rstrip("/")
    # Native endpoints sit next to the OpenAI-compatible /v1
    root = base.removesuffix("/v1")
    headers = {"Authorization": f"Bearer {llm.api_key.get_secret_value()}"}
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
        # LM Studio: max_context_length is the trained maximum, so only loaded ones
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
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return None


class ContextWindowResolver:
    """A model's window: the one set in Settings, else the one the LLM server reports,
    else DEFAULT_CONTEXT_WINDOW."""

    def __init__(
        self,
        get_llm_config: Callable[[], LLMConfig],
        get_overrides: Callable[[], dict[str, int]],
        detect: Callable[[LLMConfig], dict[str, int]] = detect_context_windows,
    ):
        self._get_llm_config = get_llm_config
        self._get_overrides = get_overrides
        self._detect = detect
        self._lock = threading.Lock()
        self._cache: tuple[str, float, dict[str, int]] | None = None

    def detected(self) -> dict[str, int]:
        """What the LLM server reports, cached for CACHE_SECONDS. {} if it can't be
        reached. The key "*" applies to every model."""
        try:
            llm = self._get_llm_config()
        except NotConfiguredError:
            return {}
        with self._lock:
            cache = self._cache
            if cache and cache[0] == llm.api_url and cache[1] > time.monotonic():
                return cache[2]
        windows = self._detect(llm)
        with self._lock:
            self._cache = (llm.api_url, time.monotonic() + CACHE_SECONDS, windows)
        return windows

    def get(self, model: str) -> int:
        if override := self._get_overrides().get(model):
            return override
        detected = self.detected()
        if window := detected.get(model) or detected.get("*"):
            return window
        logger.info(
            "The LLM server doesn't report %s's context window, using %d. Set it in"
            " Settings if that's wrong.",
            model,
            DEFAULT_CONTEXT_WINDOW,
        )
        return DEFAULT_CONTEXT_WINDOW
