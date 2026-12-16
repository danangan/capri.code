"""A fake OpenAI-compatible chat server, as backend-go's tests use httptest."""

import json
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from capri.core.llm.gateway import Endpoint


@dataclass
class Reply:
    content: str = ""
    reasoning: str = ""
    usage: dict | None = None
    drop: bool = False
    """Closes the connection without answering."""


@dataclass
class Server:
    endpoint: Endpoint
    requests: list[dict] = field(default_factory=list)


def _chunks(reply: Reply) -> Iterator[dict]:
    delta: dict[str, Any] = {"role": "assistant", "content": reply.content}
    if reply.reasoning:
        delta["reasoning_content"] = reply.reasoning
    yield {"choices": [{"index": 0, "delta": delta}]}
    yield {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}
    if reply.usage:
        yield {"choices": [], "usage": reply.usage}


def _completion(reply: Reply) -> dict:
    message: dict[str, Any] = {"role": "assistant", "content": reply.content}
    if reply.reasoning:
        message["reasoning_content"] = reply.reasoning
    body: dict[str, Any] = {
        "id": "1",
        "object": "chat.completion",
        "model": "model",
        "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
    }
    if reply.usage:
        body["usage"] = reply.usage
    return body


@contextmanager
def openai_server(answer: Callable[[dict], Reply]) -> Iterator[Server]:
    """Answers each chat request with `answer(body)`, streamed if it asks for that."""
    server = Server(Endpoint(url="", token="key"))

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            server.requests.append(body)
            reply = answer(body)
            if reply.drop:
                self.close_connection = True
                self.connection.close()
                return
            self.send_response(200)
            if body.get("stream"):
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for chunk in _chunks(reply):
                    self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
                self.wfile.write(b"data: [DONE]\n\n")
            else:
                data = json.dumps(_completion(reply)).encode()
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        def log_message(self, *args):
            pass

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    server.endpoint = Endpoint(url=f"http://127.0.0.1:{http.server_port}", token="key")
    try:
        yield server
    finally:
        http.shutdown()
        http.server_close()
