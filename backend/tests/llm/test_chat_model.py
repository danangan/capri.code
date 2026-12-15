"""backend-go's llm/openai_test.go, for the chat model the agents use."""

import json
import socketserver
import threading
from http.server import BaseHTTPRequestHandler

import openai
import pytest
from langchain.messages import HumanMessage

from capri.core.llm import SESSION_HEADER, Endpoint
from capri.core.llm.chat_model import create_chat_model, describe_error

REPLY = {
    "id": "reply",
    "object": "chat.completion",
    "created": 0,
    "model": "m",
    "choices": [
        {
            "index": 0,
            "message": {"role": "assistant", "content": "hello"},
            "finish_reason": "stop",
        }
    ],
}


class _Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = True


@pytest.fixture
def provider():
    """Answers each request with the next of `answers`: a (status, body) pair, or
    "drop" to close the connection without answering."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            self.server.requests.append((self.headers, json.loads(body)))
            answer = self.server.answers.pop(0)
            if answer == "drop":
                self.close_connection = True
                self.connection.close()
                return
            status, reply = answer
            data = json.dumps(reply).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = _Server(("127.0.0.1", 0), Handler)
    server.requests, server.answers = [], []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def chat_model(provider, model="claude/claude-opus-5-5", **options):
    endpoint = Endpoint(
        url=f"http://127.0.0.1:{provider.server_address[1]}/v1", token="token"
    )
    return create_chat_model(endpoint, model, "session-1", **options)


def test_requests_leave_the_temperature_to_the_provider(provider):
    provider.answers = [(200, REPLY)]
    assert chat_model(provider).invoke([HumanMessage("hi")]).text == "hello"

    headers, body = provider.requests[0]
    assert "temperature" not in body
    assert body["model"] == "claude/claude-opus-5-5"
    assert headers["Authorization"] == "Bearer token"
    assert headers[SESSION_HEADER] == "session-1"


def test_a_request_is_sent_again_when_the_connection_dies_before_it_answers(
    provider, monkeypatch
):
    # The SDK waits between retries
    monkeypatch.setattr(openai._base_client, "INITIAL_RETRY_DELAY", 0.001)
    provider.answers = ["drop", (200, REPLY)]
    assert chat_model(provider).invoke([HumanMessage("hi")]).text == "hello"
    assert len(provider.requests) == 2


def test_an_error_names_the_provider_status_and_model(provider):
    provider.answers = [(400, {"error": {"message": "Upstream request failed"}})]
    model = chat_model(provider, "some-model", max_retries=0)
    with pytest.raises(openai.APIStatusError) as raised:
        model.invoke([HumanMessage("hi")])
    assert describe_error(raised.value, "some-model") == (
        "the LLM provider returned HTTP 400 for model some-model:"
        " Upstream request failed"
    )


def test_an_error_without_detail_says_so(provider):
    provider.answers = [(502, {"unexpected": True})]
    model = chat_model(provider, "some-model", max_retries=0)
    with pytest.raises(openai.APIStatusError) as raised:
        model.invoke([HumanMessage("hi")])
    assert describe_error(raised.value, "some-model").endswith(
        "HTTP 502 for model some-model: no error detail in the response"
    )
