import ipaddress
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from types import SimpleNamespace

import pytest

from capri.core.agent.tools import browser as module
from capri.core.agent.tools.browser import create_web_browser
from capri.core.agent.tools.page_text import select_text
from capri.core.agent.tools.tools import create_tools

HTML = b"""<html><head><style>hidden-style</style></head><body>
<script>hidden-script</script><h1>Title</h1><p>First</p><p>Second<br>line</p>
<pre><span>x</span> <span>=</span> <span>1</span>
    y = 2</pre><a href="../docs?a=1,2">Docs</a> caf\xc3\xa9
<a href="http://[bad">Broken</a></body></html>"""


class FakeModel:
    def __init__(self):
        self.prompts = []

    def invoke(self, prompt):
        self.prompts.append(prompt)
        return SimpleNamespace(text="answer")


@pytest.fixture
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.server.paths.append(self.path)
            status, headers, body = self.server.pages.get(self.path, (404, {}, b""))
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.pages, server.paths = {}, []
    server.url = f"http://127.0.0.1:{server.server_port}"
    Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def model():
    return FakeModel()


def browser_for(model, max_chars=10_000):
    browser = create_web_browser(model, max_chars)
    return lambda url, question="": browser.run_fn(
        None,  # ty: ignore[invalid-argument-type]
        {"url": url, "question": question},
    )


@pytest.fixture
def browse(model, monkeypatch):
    """Lets pages from the local test server through."""
    monkeypatch.setattr(module, "address_allowed", lambda ip: True)
    return browser_for(model)


def html(body=HTML, status=200, **headers):
    return status, {"Content-Type": "text/html; charset=utf-8"} | headers, body


def test_reads_html_and_follows_redirects(server, browse, model):
    server.pages["/old"] = (302, {"Location": "/guide/page?q=a,b"}, b"")
    server.pages["/guide/page?q=a,b"] = html()

    assert browse(f"{server.url}/old", "What is x?") == "answer"
    prompt = model.prompts[0]
    assert "Answer this question: What is x?" in prompt
    assert f'<page url="{server.url}/guide/page?q=a,b">' in prompt
    assert f"[Docs]({server.url}/docs?a=1,2) café" in prompt
    assert "x = 1\n    y = 2" in prompt
    assert "First\n\nSecond\nline" in prompt
    assert "hidden" not in prompt


def test_summarizes_without_a_question(server, browse, model):
    server.pages["/data"] = (200, {"Content-Type": "application/json"}, b'{"a": 1}')
    assert browse(f"{server.url}/data") == "answer"
    assert "Summarize the page." in model.prompts[0]
    assert '{"a": 1}' in model.prompts[0]


@pytest.mark.parametrize(
    ("page", "error"),
    [
        ((404, {}, b""), "404"),
        ((200, {"Content-Type": "image/png"}, b"\x89PNG\xff"), "image/png"),
        ((200, {}, b"text"), "none"),
        (html(b"<script>app()</script>"), "JavaScript"),
        ((302, {"Location": "file:///etc/passwd"}, b""), "http"),
    ],
)
def test_page_errors_are_returned(server, browse, model, page, error):
    server.pages["/page"] = page
    result = browse(f"{server.url}/page")
    assert result.startswith("Error: ")
    assert error in result
    assert not model.prompts


@pytest.mark.parametrize(
    "url", ["", "example.com", "file:///etc/passwd", "http://", "-o/tmp/x", "http://[x"]
)
def test_invalid_urls_are_rejected(browse, model, url):
    assert browse(url).startswith("Error: ")
    assert not model.prompts


def test_url_is_sent_as_written(server, browse):
    browse(f"{server.url}/$(touch injected)")
    browse(f"{server.url}/{{a,b}}")
    assert server.paths == ["/$(touch%20injected)", "/%7Ba,b%7D"]


def test_large_pages_are_cut(server, browse, model, monkeypatch):
    monkeypatch.setattr(module, "MAX_PAGE_BYTES", 100)
    server.pages["/big"] = (200, {"Content-Type": "text/plain"}, b"a" * 5000)
    assert browse(f"{server.url}/big") == "answer"
    assert "a" * 100 in model.prompts[0]
    assert "a" * 101 not in model.prompts[0]


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://localhost/",
        "http://10.0.0.1/",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://100.64.0.1/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://0.0.0.0/",
    ],
)
def test_local_and_private_addresses_are_refused(model, url):
    result = browser_for(model)(url)
    assert result.startswith("Error: ")
    assert "local or private address" in result
    assert not model.prompts


def test_redirects_to_local_addresses_are_refused(server, model, monkeypatch):
    checked = []

    def first_only(ip):
        """The first URL's lookup and connection"""
        checked.append(ip)
        return len(checked) <= 2

    monkeypatch.setattr(module, "address_allowed", first_only)
    server.pages["/go"] = (302, {"Location": f"{server.url}/admin"}, b"")
    server.pages["/admin"] = html()
    result = browser_for(model)(f"{server.url}/go")
    assert result.startswith("Error: ") and "local or private address" in result
    assert server.paths == ["/go"]
    assert not model.prompts


@pytest.mark.parametrize(
    ("ip", "allowed"),
    [
        ("93.184.215.14", True),
        ("2606:4700::6810:85e5", True),
        ("127.0.0.1", False),
        ("::ffff:10.1.2.3", False),
        ("fe80::1", False),
        ("fd00::1", False),
    ],
)
def test_address_allowed(ip, allowed):
    assert module.address_allowed(ipaddress.ip_address(ip)) is allowed


def test_long_pages_keep_the_most_relevant_parts():
    text = "intro " * 2000 + "The timeout option is 30 seconds. " + "outro " * 2000
    selected = select_text(text, "What is the timeout option?", 4000)
    assert "timeout option is 30" in selected
    assert len(selected) <= 4000
    assert select_text(text, "", 4000).startswith("intro")
    assert select_text("short", "question", 4000) == "short"
    assert len(select_text(text, "timeout", 500)) == 500


def test_agent_has_the_tools(model):
    names = {tool.name for tool in create_tools(model, 32_768)}
    assert {"calculator", "web_browser"} <= names
    browser = next(t for t in create_tools(model, 1000) if t.name == "web_browser")
    # What the model sees: no runtime argument
    assert set(browser.args) == {
        "url",
        "question",
    }
