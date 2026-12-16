"""The client for the LLM gateway, and the context window lookups the other packages
share."""

from .client import LLMClient, pick_default_model
from .context_window import DEFAULT_CONTEXT_WINDOW, ContextWindowResolver
from .errors import GatewayNotRunningError, LLMNotConfiguredError, LLMUnavailableError
from .gateway import (
    SESSION_HEADER,
    Endpoint,
    GatewayModel,
    GatewayModels,
    ProviderError,
    gateway_file,
    gateway_ready,
    list_gateway_models,
    load_endpoint,
    save_endpoint,
)

__all__ = [
    "DEFAULT_CONTEXT_WINDOW",
    "SESSION_HEADER",
    "ContextWindowResolver",
    "Endpoint",
    "GatewayModel",
    "GatewayModels",
    "GatewayNotRunningError",
    "LLMClient",
    "LLMNotConfiguredError",
    "LLMUnavailableError",
    "ProviderError",
    "gateway_file",
    "gateway_ready",
    "list_gateway_models",
    "load_endpoint",
    "pick_default_model",
    "save_endpoint",
]
