import asyncio
import threading
import time

import httpx

from ..llm.context_window import detect_context_windows
from ..llm.gateway import MAX_BODY_BYTES, GatewayModel, GatewayModels, ProviderError
from ..settings.dto import LLMProvider
from ..settings.providers import MODEL_SEPARATOR
from .flavors import flavor_of

LIST_TIMEOUT_SECONDS = 10
WINDOW_CACHE_SECONDS = 60
"""Servers load and unload models, which changes the windows they report."""


class WindowCache:
    """Each provider's detected windows, by its URL."""

    def __init__(self):
        self._lock = threading.Lock()
        self._entries: dict[str, tuple[float, dict[str, int]]] = {}

    def get(self, provider: LLMProvider) -> dict[str, int]:
        with self._lock:
            entry = self._entries.get(provider.api_url)
        if entry and entry[0] > time.monotonic():
            return entry[1]
        windows = detect_context_windows(
            provider.api_url, provider.api_key.get_secret_value()
        )
        with self._lock:
            self._entries[provider.api_url] = (
                time.monotonic() + WINDOW_CACHE_SECONDS,
                windows,
            )
        return windows


async def list_models(
    client: httpx.AsyncClient, windows: WindowCache, providers: list[LLMProvider]
) -> GatewayModels:
    """Every provider's models, as "provider/model", in the providers' order. A
    provider that can't be listed is in errors, so the others still can be used."""
    results = await asyncio.gather(
        *(_list_provider(client, windows, p) for p in providers),
        return_exceptions=True,
    )
    listed = GatewayModels()
    for provider, result in zip(providers, results, strict=True):
        if isinstance(result, BaseException):
            message = str(result) or type(result).__name__
            listed.errors.append(ProviderError(provider=provider.name, message=message))
        else:
            listed.data.extend(result)
    return listed


async def _list_provider(
    client: httpx.AsyncClient, windows: WindowCache, provider: LLMProvider
) -> list[GatewayModel]:
    flavor = flavor_of(provider)
    detected = asyncio.create_task(
        asyncio.to_thread(windows.get, provider) if flavor.probe_windows else _nothing()
    )
    try:
        entries = await _fetch(client, provider)
    except BaseException:
        detected.cancel()
        raise
    found = await detected
    models = []
    for entry in entries:
        model_id = entry.get("id") if isinstance(entry, dict) else None
        if not isinstance(model_id, str) or not model_id:
            continue
        window = _first_positive(
            # vLLM and SGLang
            entry.get("max_model_len"),
            # OpenRouter and OpenCode
            entry.get("context_length"),
            # Anthropic
            entry.get("max_input_tokens"),
            found.get(model_id),
            found.get("*"),
        )
        models.append(
            GatewayModel(
                id=provider.name + MODEL_SEPARATOR + model_id,
                owned_by=provider.name,
                context_length=window,
            )
        )
    return models


async def _nothing() -> dict[str, int]:
    return {}


async def _fetch(client: httpx.AsyncClient, provider: LLMProvider) -> list:
    flavor = flavor_of(provider)
    headers: dict[str, str] = {}
    flavor.authorize(headers, provider.api_key.get_secret_value())
    response = await client.get(
        provider.api_url.rstrip("/") + "/models" + flavor.models_query,
        headers=headers,
        timeout=LIST_TIMEOUT_SECONDS,
    )
    body = response.content[:MAX_BODY_BYTES]
    if response.status_code >= 400:
        text = body.decode(errors="replace")[:300]
        raise RuntimeError(f"HTTP {response.status_code}: {text}")
    try:
        payload = response.json()
        entries = payload.get("data") or []
        if not isinstance(entries, list):
            raise TypeError
    except (ValueError, AttributeError, TypeError) as e:
        raise RuntimeError("unexpected response, check the provider's API URL") from e
    return entries


def _first_positive(*values: object) -> int:
    for value in values:
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return value
    return 0
