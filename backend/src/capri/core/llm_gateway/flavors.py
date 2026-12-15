"""What differs between provider types: their headers, and how to list every model.
Each is reached through its OpenAI-compatible API, so bodies pass through as is."""

from collections.abc import Callable, MutableMapping
from dataclasses import dataclass

from ..settings import providers
from ..settings.dto import LLMProvider

ANTHROPIC_VERSION = "2023-06-01"
USER_AGENT = "capri"
"""Names Capri to providers that ask clients to identify themselves."""

Headers = MutableMapping[str, str]


@dataclass(frozen=True)
class Flavor:
    authorize: Callable[[Headers, str], None]
    """Sets the provider's key, and any header every request needs."""
    session: Callable[[Headers, str], None] | None = None
    """Passes on the chat or run id, for providers that route or cache by it."""
    models_query: str = ""
    """Added to /models, such as to get every page."""
    probe_windows: bool = False
    """Also asks the server's own APIs for context windows, as local servers have them."""


def _bearer(headers: Headers, key: str):
    headers["Authorization"] = f"Bearer {key}"


# https://platform.claude.com/docs/en/api/openai-sdk
def _anthropic(headers: Headers, key: str):
    headers.pop("Authorization", None)
    headers["x-api-key"] = key
    headers["anthropic-version"] = ANTHROPIC_VERSION


# https://opencode.ai/docs/go
def _opencode_go(headers: Headers, key: str):
    _bearer(headers, key)
    headers["User-Agent"] = USER_AGENT


def _opencode_session(headers: Headers, session: str):
    headers["x-opencode-session"] = session


FLAVORS = {
    providers.OPENAI: Flavor(authorize=_bearer, probe_windows=True),
    # The list has 20 models a page unless told otherwise
    providers.ANTHROPIC: Flavor(authorize=_anthropic, models_query="?limit=1000"),
    providers.OPENCODE_GO: Flavor(authorize=_opencode_go, session=_opencode_session),
}


def flavor_of(provider: LLMProvider) -> Flavor:
    return FLAVORS.get(provider.type, FLAVORS[providers.OPENAI])
