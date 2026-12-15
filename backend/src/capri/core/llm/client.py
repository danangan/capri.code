from collections.abc import Callable

from .errors import LLMNotConfiguredError, LLMUnavailableError
from .gateway import Endpoint, GatewayModels, list_gateway_models

TIMEOUT_SECONDS = 10


def pick_default_model(models: list[str], preferred: str | None = None) -> str | None:
    """The preferred model if the providers list it, otherwise the first one. None if
    they list none."""
    if preferred in models:
        return preferred
    return models[0] if models else None


class LLMClient:
    """Lists every provider's models through the gateway."""

    def __init__(
        self,
        get_endpoint: Callable[[], Endpoint],
        has_providers: Callable[[], bool],
        get_preferred_model: Callable[[], str | None] = lambda: None,
    ):
        self._get_endpoint = get_endpoint
        self._has_providers = has_providers
        self._get_preferred_model = get_preferred_model

    def list_models(self) -> GatewayModels:
        """Fails only if no provider is set up or the gateway can't be reached. A
        provider that can't be reached is in the result's errors."""
        if not self._has_providers():
            raise LLMNotConfiguredError("Add an LLM provider in Settings")
        return list_gateway_models(self._get_endpoint(), TIMEOUT_SECONDS)

    def get_preferred_model(self) -> str | None:
        return self._get_preferred_model()

    def get_default_model(self) -> str:
        """There's no default until a provider answers with its models."""
        model = pick_default_model(
            self.list_models().ids(), self._get_preferred_model()
        )
        if model is None:
            raise LLMUnavailableError("no LLM provider lists any models")
        return model
