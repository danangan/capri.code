"""backend-go's llm/gateway_test.go."""

import stat

import pytest
from servers import free_url, serve
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from capri.core.llm import (
    Endpoint,
    GatewayNotRunningError,
    gateway_file,
    gateway_ready,
    load_endpoint,
    save_endpoint,
)


def test_the_endpoint_is_saved_next_to_the_database(tmp_path):
    database = tmp_path / "data" / "capri-go.db"
    database.parent.mkdir()
    endpoint = Endpoint(url="http://127.0.0.1:4321/v1", token="token")
    save_endpoint(database, endpoint)

    path = gateway_file(database)
    assert path == tmp_path / "data" / "llm-gateway.json"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert load_endpoint(database) == endpoint
    assert [p.name for p in path.parent.iterdir()] == ["llm-gateway.json"]


def test_a_missing_endpoint_means_the_gateway_is_not_running(tmp_path):
    with pytest.raises(GatewayNotRunningError, match="isn't running"):
        load_endpoint(tmp_path / "capri-go.db")


@pytest.mark.parametrize(
    "contents",
    ["not json", '{"url":"","token":""}', '{"url":"http://127.0.0.1/v1"}'],
)
def test_an_invalid_endpoint_file_is_not_used(tmp_path, contents):
    database = tmp_path / "capri-go.db"
    gateway_file(database).write_text(contents)
    with pytest.raises(GatewayNotRunningError, match="invalid"):
        load_endpoint(database)


def test_gateway_ready_asks_the_gateways_health_check():
    seen = []

    async def healthz(request: Request):
        seen.append((request.url.path, request.headers.get("Authorization")))
        return Response(status_code=204)

    app = Starlette(routes=[Route("/{path:path}", healthz)])
    with serve(app) as url:
        assert gateway_ready(Endpoint(url=f"{url}/v1", token="token"), timeout=1)
    assert seen == [("/healthz", "Bearer token")]


def test_a_gateway_that_is_not_listening_is_not_ready():
    endpoint = Endpoint(url=f"{free_url()}/v1", token="token")
    assert not gateway_ready(endpoint, timeout=1)
