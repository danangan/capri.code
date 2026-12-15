"""The LLM gateway's endpoint file and the client side of its API."""

import json
import os
import tempfile
from pathlib import Path

import httpx
from pydantic import BaseModel, Field, ValidationError

from .errors import GatewayNotRunningError, LLMUnavailableError

SESSION_HEADER = "X-Capri-Session"
"""Carries the chat or run id to the gateway, which passes it on to providers that
group requests by session."""

MAX_BODY_BYTES = 10 << 20


class Endpoint(BaseModel):
    """Where the LLM gateway listens and the token it takes. The gateway writes it next
    to the database when it starts, and the API and worker read it."""

    url: str
    """OpenAI-compatible, such as http://127.0.0.1:1234/v1"""
    token: str


class GatewayModel(BaseModel):
    id: str
    object: str = "model"
    owned_by: str
    context_length: int = 0
    """0 when the provider doesn't report it."""


class ProviderError(BaseModel):
    """A provider the gateway couldn't list models from."""

    provider: str
    message: str


class GatewayModels(BaseModel):
    object: str = "list"
    data: list[GatewayModel] = Field(default_factory=list)
    errors: list[ProviderError] = Field(default_factory=list)

    def ids(self) -> list[str]:
        """The "provider/model" ids, in the gateway's order."""
        return [model.id for model in self.data]

    def to_json(self) -> dict:
        """In Go's shape, which leaves out a context_length of 0."""
        body = self.model_dump()
        for model in body["data"]:
            if not model["context_length"]:
                del model["context_length"]
        return body


def gateway_file(database_path: Path) -> Path:
    """Next to the database, since the gateway reads that database's providers."""
    return database_path.parent / "llm-gateway.json"


def load_endpoint(database_path: Path) -> Endpoint:
    try:
        data = gateway_file(database_path).read_bytes()
    except FileNotFoundError:
        raise GatewayNotRunningError("the LLM gateway isn't running") from None
    try:
        endpoint = Endpoint.model_validate_json(data)
    except ValidationError:
        endpoint = None
    if endpoint is None or not endpoint.url or not endpoint.token:
        raise GatewayNotRunningError("the LLM gateway's endpoint file is invalid")
    return endpoint


def save_endpoint(database_path: Path, endpoint: Endpoint):
    """Replaces the file in one step, readable only by the user, since it has the token."""
    path = gateway_file(database_path)
    descriptor, temp = tempfile.mkstemp(
        prefix=".llm-gateway-", suffix=".json", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w") as file:
            json.dump(endpoint.model_dump(), file)
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def gateway_ready(endpoint: Endpoint, timeout: float) -> bool:
    """Whether the gateway answers on its endpoint."""
    url = httpx.URL(endpoint.url).copy_with(path="/healthz")
    try:
        response = httpx.get(
            url,
            headers={"Authorization": f"Bearer {endpoint.token}"},
            timeout=timeout,
        )
    except httpx.HTTPError, ValueError:
        return False
    return response.status_code < 300


def list_gateway_models(
    endpoint: Endpoint, timeout: float, transport: httpx.BaseTransport | None = None
) -> GatewayModels:
    """Every provider's models."""
    try:
        with httpx.Client(timeout=timeout, transport=transport) as client:
            response = client.get(
                endpoint.url.rstrip("/") + "/models",
                headers={"Authorization": f"Bearer {endpoint.token}"},
            )
    except httpx.HTTPError as e:
        raise LLMUnavailableError(f"could not reach the LLM gateway: {e}") from e
    body = response.content[:MAX_BODY_BYTES]
    if response.status_code >= 400:
        text = body.decode(errors="replace")[:300]
        raise LLMUnavailableError(
            f"the LLM gateway returned HTTP {response.status_code}: {text}"
        )
    try:
        return GatewayModels.model_validate_json(body)
    except ValidationError as e:
        raise LLMUnavailableError("unexpected response from the LLM gateway") from e
