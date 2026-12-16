import re

from .dto import LLMProvider

SECTION = "llm_providers"

MODEL_SEPARATOR = "/"
"""Joins a provider's name and its upstream model id, as in "anthropic/claude-opus".
Only the first one splits them, since upstream ids can have their own."""

OPENAI = "openai"
ANTHROPIC = "anthropic"
OPENCODE_GO = "opencode-go"
PROVIDER_TYPES = (OPENAI, ANTHROPIC, OPENCODE_GO)
"""Every type is reached through its OpenAI-compatible API."""

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}")
_API_URL = re.compile(r"https?://\S+")


def valid_name(name: str) -> bool:
    """Whether the name can prefix model ids."""
    return _NAME.fullmatch(name) is not None


def valid_type(provider_type: str) -> bool:
    return provider_type in PROVIDER_TYPES


def valid_api_url(url: str) -> bool:
    return _API_URL.fullmatch(url) is not None


def type_for(api_url: str) -> str:
    """The type of a provider saved before types existed, which the gateway told apart
    by its URL."""
    return OPENCODE_GO if "opencode" in api_url.lower() else OPENAI


def split_model(model: str) -> tuple[str, str] | None:
    """ "provider/model" as the provider's name and the upstream id."""
    provider, separator, upstream = model.partition(MODEL_SEPARATOR)
    return (provider, upstream) if separator and provider and upstream else None


def find_provider(providers: list[LLMProvider], name: str) -> LLMProvider | None:
    """Ignores case."""
    return next((p for p in providers if p.name.lower() == name.lower()), None)
