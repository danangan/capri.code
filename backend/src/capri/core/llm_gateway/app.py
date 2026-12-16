"""The sidecar between Capri's agents and the LLM providers. It takes OpenAI-compatible
requests for "provider/model", sends them to that provider with the upstream model id
and the provider's key, and lists every provider's models. The API and worker never see
a provider's key."""

import hmac
import json
from collections.abc import Callable
from contextlib import asynccontextmanager

import httpx
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from ..llm.gateway import SESSION_HEADER
from ..settings import providers
from ..settings.dto import LLMProvider
from .flavors import flavor_of
from .models import WindowCache, list_models

MAX_REQUEST_BYTES = 64 << 20
# Neither passes through a proxy
HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "proxy-connection",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
}
METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]


def error(status: int, message: str) -> JSONResponse:
    """In OpenAI's shape, so clients show the message."""
    return JSONResponse(
        {"error": {"message": message, "type": "llm_gateway"}}, status_code=status
    )


class _BadRequest(Exception):
    def __init__(self, status: int, message: str):
        self.status, self.message = status, message


def create_app(
    token: str,
    get_providers: Callable[[], list[LLMProvider]],
    transport: httpx.AsyncBaseTransport | None = None,
) -> Starlette:
    windows = WindowCache()
    # Replies stream for as long as the model takes
    client = httpx.AsyncClient(
        transport=transport, timeout=httpx.Timeout(None, connect=30)
    )

    async def handle(request: Request) -> Response:
        authorization = request.headers.get("authorization", "")
        sent = authorization.removeprefix("Bearer ").strip()
        if not hmac.compare_digest(sent.encode(), token.encode()):
            return error(401, "missing or wrong LLM gateway token")
        path = request.url.path
        if path == "/healthz":
            return Response(status_code=204)
        if request.method == "GET" and path == "/v1/models":
            models = await list_models(client, windows, get_providers())
            return JSONResponse(models.to_json())
        if path.startswith("/v1/"):
            try:
                return await proxy(request)
            except _BadRequest as e:
                return error(e.status, e.message)
        return error(404, "not found")

    async def proxy(request: Request) -> Response:
        body = await _read_body(request)
        try:
            fields = json.loads(body)
        except ValueError:
            fields = None
        model = fields.get("model") if isinstance(fields, dict) else None
        if not isinstance(fields, dict) or not isinstance(model, str) or not model:
            raise _BadRequest(400, "the request must be a JSON object with a model")
        provider, upstream = route(model)
        fields["model"] = upstream
        body = json.dumps(fields, separators=(",", ":")).encode()

        flavor = flavor_of(provider)
        # Case-insensitive, so a flavor replaces or removes the client's own headers
        headers = httpx.Headers(
            [
                (name, value)
                for name, value in request.headers.items()
                if name not in HOP_BY_HOP
                and name not in ("host", "content-length", SESSION_HEADER.lower())
            ]
        )
        flavor.authorize(headers, provider.api_key.get_secret_value())
        session = request.headers.get(SESSION_HEADER)
        if session and flavor.session:
            flavor.session(headers, session)
        url = provider.api_url.rstrip("/") + path_after_v1(request)
        upstream_request = client.build_request(
            request.method, url, headers=headers, content=body
        )
        try:
            response = await client.send(upstream_request, stream=True)
        except httpx.HTTPError as e:
            return error(502, f"could not reach the {provider.name} provider: {e}")
        return StreamingResponse(
            response.aiter_raw(),
            status_code=response.status_code,
            headers={
                name: value
                for name, value in response.headers.items()
                if name not in HOP_BY_HOP and name != "content-length"
            },
            background=BackgroundTask(response.aclose),
        )

    def route(model: str) -> tuple[LLMProvider, str]:
        split = providers.split_model(model)
        if split is None:
            raise _BadRequest(
                400,
                f'the model "{model}" has no provider. Pick a model again, which'
                " gives it one",
            )
        name, upstream = split
        provider = providers.find_provider(get_providers(), name)
        if provider is None:
            raise _BadRequest(
                404,
                f'no LLM provider is named "{name}". Add it in Settings, or pick'
                " another model",
            )
        return provider, upstream

    @asynccontextmanager
    async def lifespan(_app: Starlette):
        yield
        await client.aclose()

    return Starlette(
        routes=[Route("/{path:path}", handle, methods=METHODS)], lifespan=lifespan
    )


def path_after_v1(request: Request) -> str:
    path = request.url.path.removeprefix("/v1")
    query = request.url.query
    return f"{path}?{query}" if query else path


async def _read_body(request: Request) -> bytes:
    chunks, size = [], 0
    try:
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_REQUEST_BYTES:
                raise _BadRequest(413, "the request is too large")
            chunks.append(chunk)
    except _BadRequest:
        raise
    except Exception as e:
        raise _BadRequest(400, f"could not read the request: {e}") from e
    return b"".join(chunks)
