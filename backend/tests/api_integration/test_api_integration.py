from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from types import SimpleNamespace

import pytest
from langchain_core.tools import StructuredTool

from loom_code.core.agent.context import AgentContext
from loom_code.core.agent.tools.api_integration import (
    IntegrationError,
    build_command,
    build_url,
    create_api_tools,
)
from loom_code.core.api_integration.dto import ApiIntegration, NewApiIntegration
from loom_code.core.sandbox.workspace import WorkspaceSandboxProvider

SECRET = "glpat-secret-token"
BODY = {
    "name": "GitLab",
    "description": "Issues and merge requests",
    "auth_method": "bearer_token",
    "base_url": "https://gitlab.example.com/api/v4/",
    "secret": f" {SECRET} ",
}
API = ApiIntegration(
    name="GitLab",
    description="Issues",
    auth_method="bearer_token",
    base_url="https://gitlab.example.com/api/v4",
    secret=SECRET,
)


def test_api_integrations_are_saved_without_returning_secrets(client, tmp_path):
    assert client.get("/api-integrations").json() == []
    response = client.post("/api-integrations", json=BODY)
    assert response.status_code == 201
    created = response.json()
    assert "secret" not in created
    assert created["base_url"] == "https://gitlab.example.com/api/v4"
    assert client.get("/api-integrations").json() == [created]
    assert SECRET.encode() not in (tmp_path / "test.db").read_bytes()

    assert client.post("/api-integrations", json=BODY).status_code == 409
    assert client.delete(f"/api-integrations/{created['id']}").status_code == 204
    assert client.delete(f"/api-integrations/{created['id']}").status_code == 404
    assert client.get("/api-integrations").json() == []


@pytest.mark.parametrize(
    "change",
    [
        {"base_url": "ftp://example.com"},
        {"base_url": "https://user:pw@example.com"},
        {"base_url": "https://example.com/?a=1"},
        {"auth_method": "basic"},
        {"secret": "two\nlines"},
        {"secret": "  "},
        {"name": ""},
        {"description": ""},
    ],
)
def test_invalid_api_integrations_are_rejected(client, change):
    assert client.post("/api-integrations", json=BODY | change).status_code == 422


def test_the_agent_gets_decrypted_secrets(api_integration_service):
    api_integration_service.create(
        NewApiIntegration("GitLab", "Issues", "bearer_token", API.base_url, SECRET)
    )
    assert api_integration_service.list_for_agent() == [API]
    assert SECRET not in repr(API)


@pytest.mark.parametrize(
    ("path", "url"),
    [
        (
            "/projects?per_page=5",
            "https://gitlab.example.com/api/v4/projects?per_page=5",
        ),
        ("projects", "https://gitlab.example.com/api/v4/projects"),
        ("", "https://gitlab.example.com/api/v4/"),
        (
            "https://GITLAB.example.com/api/v4/user",
            "https://GITLAB.example.com/api/v4/user",
        ),
    ],
)
def test_urls_are_under_the_base_url(path, url):
    assert build_url(API, path) == url


@pytest.mark.parametrize(
    "path",
    [
        "https://evil.example.com/api/v4/user",
        "https://gitlab.example.com.evil.com/api/v4",
        "https://token@evil.example.com/api/v4",
        "http://gitlab.example.com/api/v4/user",
        "https://gitlab.example.com/other",
        "https://gitlab.example.com/api/v4x",
        "/../../admin",
        "/a#fragment",
    ],
)
def test_other_urls_are_refused(path):
    with pytest.raises(IntegrationError, match="only accepts URLs under"):
        build_url(API, path)


@pytest.mark.parametrize(
    ("method", "headers", "error"),
    [
        ("TRACE", [], "methods"),
        ("GET", ["Authorization: Bearer x"], "adds the Authorization header"),
        ("GET", ["X-A: 1\r\nX-B: 2"], "Not a header"),
        ("GET", ["no colon"], "Not a header"),
    ],
)
def test_bad_requests_are_refused(method, headers, error):
    with pytest.raises(IntegrationError, match=error):
        build_command(API, API.base_url, method, headers, None)


@pytest.fixture
def api_server():
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def _reply(self):
            length = int(self.headers.get("Content-Length") or 0)
            seen.append(
                (
                    self.command,
                    self.path,
                    self.headers.get("Authorization"),
                    self.headers.get("Content-Type"),
                    self.rfile.read(length).decode(),
                )
            )
            self.send_response(201)
            self.end_headers()
            self.wfile.write(f'{{"echo": "{self.headers["Authorization"]}"}}'.encode())

        do_GET = do_POST = _reply

        def log_message(self, format, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port, seen
    server.shutdown()
    server.server_close()


def test_authenticated_curl_adds_the_token_and_hides_it(api_server, tmp_path):
    port, seen = api_server
    api = ApiIntegration(
        name="Local",
        description="A test API",
        auth_method="bearer_token",
        base_url=f"http://127.0.0.1:{port}/api",
        secret=SECRET,
    )
    discover, curl = create_api_tools([api])
    assert isinstance(curl, StructuredTool) and curl.func
    assert discover.invoke({}) == [
        {"name": "Local", "description": "A test API", "base_url": api.base_url}
    ]

    context = AgentContext(
        "id",
        "",
        None,  # ty: ignore[invalid-argument-type]
        WorkspaceSandboxProvider(tmp_path),
    )
    runtime = SimpleNamespace(context=context)
    output = curl.func(
        runtime,
        name="Local",
        path="/items?q=a%20b",
        method="post",
        headers=["Content-Type: application/json"],
        body='{"it\'s": "$HOME"}',
    )
    assert seen == [
        (
            "POST",
            "/api/items?q=a%20b",
            f"Bearer {SECRET}",
            "application/json",
            '{"it\'s": "$HOME"}',
        )
    ]
    assert SECRET not in output
    assert '"echo": "Bearer [secret]"' in output
    assert "HTTP status: 201" in output

    with pytest.raises(IntegrationError, match="no API integration named"):
        curl.func(runtime, name="Other", path="/")


def test_no_tools_without_integrations():
    assert create_api_tools([]) == []
