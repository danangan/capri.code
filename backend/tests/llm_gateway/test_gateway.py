"""backend-go's llm_gateway/gateway_test.go."""

import asyncio
import json
import queue
import threading
from collections.abc import Callable

import httpx
import pytest
from servers import serve
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, StreamingResponse
from starlette.routing import Route

from capri.core.llm.gateway import SESSION_HEADER
from capri.core.llm_gateway.app import create_app
from capri.core.llm_gateway.flavors import ANTHROPIC_VERSION
from capri.core.settings.dto import LLMProvider

TOKEN = "gateway-token"


def provider(name: str, url: str, key: str = "key", type: str = "openai"):
    return LLMProvider(name=name, type=type, api_url=url, api_key=key)


def upstream(handle: Callable[[Request], object]) -> Starlette:
    """A provider that answers every path with `handle`."""

    async def endpoint(request: Request):
        return await handle(request)

    methods = ["GET", "POST"]
    return Starlette(routes=[Route("/{path:path}", endpoint, methods=methods)])


@pytest.fixture
def gateway():
    """Serves a gateway with the given providers and yields a client for it."""
    stack = []

    def start(*providers: LLMProvider) -> httpx.Client:
        server = serve(create_app(TOKEN, lambda: list(providers)))
        url = server.__enter__()
        stack.append(server)
        client = httpx.Client(
            base_url=url, headers={"Authorization": f"Bearer {TOKEN}"}, timeout=10
        )
        stack.append(client)
        return client

    yield start
    for item in reversed(stack):
        item.__exit__(None, None, None)


def test_the_gateway_requires_its_token():
    with serve(create_app(TOKEN, list)) as url:
        for headers in ({}, {"Authorization": "Bearer wrong"}):
            assert httpx.get(f"{url}/healthz", headers=headers).status_code == 401
        response = httpx.get(
            f"{url}/healthz", headers={"Authorization": f"Bearer {TOKEN}"}
        )
        assert response.status_code == 204


def test_the_gateway_lists_every_providers_models(gateway):
    keys = []

    async def first(request: Request):
        keys.append(request.headers.get("Authorization"))
        if request.url.path != "/v1/models":
            return PlainTextResponse("not found", 404)
        return JSONResponse(
            {
                "object": "list",
                "data": [{"id": "model-a", "max_model_len": 1000}, {"id": "model-b"}],
            }
        )

    async def second(request: Request):
        keys.append(request.headers.get("Authorization"))
        return JSONResponse(
            {"object": "list", "data": [{"id": "open/model", "context_length": 2000}]}
        )

    with serve(upstream(first)) as a, serve(upstream(second)) as b:
        client = gateway(
            provider("first", f"{a}/v1", "key-a"),
            provider("second", f"{b}/v1", "key-b"),
        )
        response = client.get("/v1/models")

    assert response.status_code == 200
    assert response.json() == {
        "object": "list",
        "data": [
            {
                "id": "first/model-a",
                "object": "model",
                "owned_by": "first",
                "context_length": 1000,
            },
            {"id": "first/model-b", "object": "model", "owned_by": "first"},
            {
                "id": "second/open/model",
                "object": "model",
                "owned_by": "second",
                "context_length": 2000,
            },
        ],
        "errors": [],
    }
    assert "Bearer key-a" in keys
    assert "Bearer key-b" in keys


def test_the_gateway_keeps_the_providers_it_can_list(gateway):
    async def good(_request: Request):
        return JSONResponse({"object": "list", "data": [{"id": "model"}]})

    async def bad(_request: Request):
        return PlainTextResponse("the server is down", 500)

    with serve(upstream(good)) as a, serve(upstream(bad)) as b:
        client = gateway(provider("good", f"{a}/v1"), provider("bad", f"{b}/v1"))
        body = client.get("/v1/models").json()

    assert [model["id"] for model in body["data"]] == ["good/model"]
    assert [error["provider"] for error in body["errors"]] == ["bad"]
    assert "HTTP 500" in body["errors"][0]["message"]


def test_the_gateway_proxies_with_the_upstream_model_and_key(gateway):
    got = {}

    async def handle(request: Request):
        got["method"], got["path"] = request.method, request.url.path
        got["auth"] = request.headers.get("Authorization")
        got["session"] = (
            request.headers.get(SESSION_HEADER),
            request.headers.get("x-opencode-session"),
        )
        got["body"] = json.loads(await request.body())
        return JSONResponse({"id": "reply"})

    with serve(upstream(handle)) as url:
        client = gateway(provider("provider", f"{url}/v1", "key-p"))
        payload = {
            "model": "provider/up/model",
            "messages": [{"role": "user", "content": "hi"}],
            "stream": True,
        }
        response = client.post(
            "/v1/chat/completions", json=payload, headers={SESSION_HEADER: "session-1"}
        )

    assert (response.status_code, response.json()) == (200, {"id": "reply"})
    assert (got["method"], got["path"]) == ("POST", "/v1/chat/completions")
    assert got["auth"] == "Bearer key-p"
    assert got["session"] == (None, None)
    assert got["body"]["model"] == "up/model"
    assert got["body"]["stream"] is True


def capture_headers(gateway, provider_type: str, model: str, key: str):
    headers = {}

    async def handle(request: Request):
        headers.update(request.headers)
        return JSONResponse({})

    with serve(upstream(handle)) as url:
        client = gateway(provider(model.split("/")[0], f"{url}/v1", key, provider_type))
        client.post(
            "/v1/chat/completions",
            json={"model": model},
            headers={SESSION_HEADER: "session"},
        )
    return headers


def test_the_gateway_sends_opencode_go_its_session_and_user_agent(gateway):
    headers = capture_headers(gateway, "opencode-go", "oc/model", "key")
    assert headers.get("x-opencode-session") == "session"
    assert SESSION_HEADER.lower() not in headers
    assert headers.get("authorization") == "Bearer key"
    assert headers.get("user-agent") == "capri"


def test_the_gateway_sends_anthropic_its_key_and_version(gateway):
    headers = capture_headers(gateway, "anthropic", "claude/claude-opus-5-5", "sk-ant")
    assert headers.get("x-api-key") == "sk-ant"
    assert headers.get("anthropic-version") == ANTHROPIC_VERSION
    # Neither the gateway's own token nor the session reaches Anthropic
    assert "authorization" not in headers
    assert "x-opencode-session" not in headers
    assert SESSION_HEADER.lower() not in headers


def test_the_gateway_lists_every_anthropic_model_with_its_window(gateway):
    got = {}

    async def handle(request: Request):
        if request.url.path != "/v1/models":
            return PlainTextResponse("not found", 404)
        got["query"] = request.url.query
        got["key"] = request.headers.get("x-api-key")
        return JSONResponse(
            {
                "data": [
                    {
                        "id": "claude-opus-5-5",
                        "type": "model",
                        "max_input_tokens": 1_000_000,
                    }
                ],
                "has_more": False,
            }
        )

    with serve(upstream(handle)) as url:
        client = gateway(provider("claude", f"{url}/v1", "sk-ant", "anthropic"))
        models = client.get("/v1/models").json()

    assert got == {"query": "limit=1000", "key": "sk-ant"}
    assert models["data"] == [
        {
            "id": "claude/claude-opus-5-5",
            "object": "model",
            "owned_by": "claude",
            "context_length": 1_000_000,
        }
    ]


@pytest.mark.parametrize(
    ("model", "status", "message"),
    [
        ("plain", 400, "has no provider"),
        ("missing/model", 404, 'no LLM provider is named "missing"'),
    ],
)
def test_the_gateway_answers_why_a_model_cannot_be_routed(
    gateway, model, status, message
):
    client = gateway(provider("provider", "http://127.0.0.1:9/v1"))
    response = client.post("/v1/chat/completions", json={"model": model})
    assert response.status_code == status
    assert message in response.json()["error"]["message"]


def test_the_gateway_streams_replies_unbuffered(gateway):
    release = threading.Event()

    async def handle(_request: Request):
        async def chunks():
            yield b"first\n"
            while not release.is_set():
                await asyncio.sleep(0.01)
            yield b"second\n"

        return StreamingResponse(chunks(), media_type="text/event-stream")

    with serve(upstream(handle)) as url:
        client = gateway(provider("provider", f"{url}/v1"))
        lines = queue.Queue()
        with client.stream(
            "POST",
            "/v1/chat/completions",
            json={"model": "provider/model", "stream": True},
        ) as response:
            reader = response.iter_lines()

            def read_first():
                lines.put(next(reader))

            threading.Thread(target=read_first, daemon=True).start()
            try:
                assert lines.get(timeout=3) == "first"
            finally:
                release.set()
            assert list(reader) == ["second"]


def test_the_gateway_answers_in_openais_error_shape(gateway):
    client = gateway()
    response = client.post("/v1/chat/completions", content=b"not json")
    assert response.status_code == 400
    assert response.json()["error"]["message"]


@pytest.mark.parametrize("payload", [b"{}", b'{"model":""}', b'{"model":5}'])
def test_the_gateway_rejects_a_request_without_a_model(gateway, payload):
    client = gateway(provider("provider", "http://127.0.0.1:9/v1"))
    assert client.post("/v1/chat/completions", content=payload).status_code == 400


def test_the_gateway_names_a_provider_it_cannot_reach(gateway):
    client = gateway(provider("provider", "http://127.0.0.1:9/v1"))
    response = client.post("/v1/chat/completions", json={"model": "provider/model"})
    assert response.status_code == 502
    assert (
        "could not reach the provider provider" in response.json()["error"]["message"]
    )
