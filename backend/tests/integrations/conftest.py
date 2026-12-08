import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest


@pytest.fixture
def api_server():
    """Records requests, and returns the responses added for them. A response can be
    a function of the request's JSON."""

    class Handler(BaseHTTPRequestHandler):
        def _respond(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            path = self.path.split("?")[0]
            self.server.requests.append(
                (self.command, self.path, json.loads(body) if body else None)
            )
            self.server.headers = self.headers
            status, response, headers = self.server.responses.get(
                (self.command, path), (404, {"errorMessages": ["Not found"]}, {})
            )
            if callable(response):
                response = response(json.loads(body))
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            if status != 204:
                is_text = isinstance(response, str)
                self.wfile.write(
                    (response if is_text else json.dumps(response)).encode()
                )

        do_GET = do_POST = do_PUT = _respond

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.requests, server.responses = [], {}
    server.url = f"http://127.0.0.1:{server.server_port}"

    def add(method, path, response, status=200, **headers):
        server.responses[method, path] = (
            status,
            response,
            {name.replace("_", "-"): value for name, value in headers.items()},
        )

    server.add = add
    Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def create_caller(api_server):
    """Calls an integration's tools, with these values for its fields."""

    def create(integration, **values):
        tools = {t.name: t for t in integration.create_tools(values.__getitem__)}

        def call(name, **args):
            return tools[f"{integration.id}_{name}"].invoke(args)

        return call

    return create
