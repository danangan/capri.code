import json

import httpx
import pytest

from capri.core.git import github as github_module
from capri.core.git.github import BASE_URL, GitHubHelper
from capri.core.settings.dto import GitHubConfig


def helper(handler, token="ghp_token") -> GitHubHelper:
    return GitHubHelper(
        lambda: GitHubConfig(api_token=token),
        "name",
        "email",
        transport=httpx.MockTransport(handler),
    )


def respond(status: int, body: bytes = b"", headers: dict | None = None):
    return helper(lambda request: httpx.Response(status, content=body, headers=headers))


def test_json_responses_are_returned_parsed():
    github = respond(200, json.dumps({"ok": True}).encode())
    assert github.request("GET", f"{BASE_URL}/repos/o/r") == {"ok": True}


def test_empty_bodies_report_the_status_instead_of_failing():
    url = f"{BASE_URL}/repos/o/r/actions/workflows/1/dispatches"
    assert respond(204).request("POST", url) == {"status": 204, "response": ""}


def test_redirects_report_where_they_point():
    github = respond(302, headers={"Location": "https://objects.example/logs"})
    url = f"{BASE_URL}/repos/o/r/actions/jobs/1/logs"
    assert github.request("GET", url) == {
        "status": 302,
        "response": "",
        "location": "https://objects.example/logs",
    }


def test_non_json_bodies_are_returned_as_text():
    assert respond(200, b"plain logs").request("GET", f"{BASE_URL}/x") == {
        "status": 200,
        "response": "plain logs",
    }


def test_errors_say_the_status_and_body():
    with pytest.raises(ValueError, match='HTTP 404: {"message":"Not Found"}'):
        respond(404, b'{"message":"Not Found"}').request("GET", f"{BASE_URL}/x")


def test_a_payload_is_sent_as_json():
    sent = []

    def handler(request: httpx.Request):
        sent.append((request.headers["Content-Type"], json.loads(request.content)))
        return httpx.Response(201, json={"number": 1})

    helper(handler).request("POST", f"{BASE_URL}/repos/o/r/pulls", {"title": "Fix"})
    assert sent == [("application/json", {"title": "Fix"})]


# Ported from backend-go's git/github_test.go

API = "http://api.test"


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setattr(github_module, "BASE_URL", API)
    return API


def test_a_foreign_next_link_is_refused_and_keeps_the_token(api):
    seen = []

    def handler(request: httpx.Request):
        seen.append((request.url.host, request.headers.get("Authorization")))
        assert request.url.params["per_page"] == "100"
        return httpx.Response(
            200,
            json=[{"full_name": "o/r", "default_branch": "main"}],
            headers={"Link": '<http://leak.test/page2>; rel="next"'},
        )

    with pytest.raises(ValueError, match=f"Only {api} URLs are allowed"):
        helper(handler, "test-token")._get_pages(f"{api}/user/repos")
    assert seen == [("api.test", "Bearer test-token")]


def test_a_checked_next_link_is_followed(api):
    seen = []

    def handler(request: httpx.Request):
        seen.append(request.headers["Authorization"])
        if request.url.params.get("page") == "2":
            return httpx.Response(200, json=[{"full_name": "o/two"}])
        return httpx.Response(
            200,
            json=[{"full_name": "o/one"}],
            headers={"Link": f'<{api}/user/repos?page=2>; rel="next"'},
        )

    pages = helper(handler, "test-token")._get_pages(f"{api}/user/repos")
    assert len(pages) == 2
    assert seen == ["Bearer test-token"] * 2


def test_a_foreign_redirect_is_refused(api):
    seen = []

    def handler(request: httpx.Request):
        seen.append(request.url.host)
        return httpx.Response(302, headers={"Location": "http://leak.test/page2"})

    with pytest.raises(ValueError):
        helper(handler)._get_pages(f"{api}/user/repos")
    assert seen == ["api.test"]


def test_only_the_api_host_is_allowed(monkeypatch):
    monkeypatch.setattr(github_module, "BASE_URL", "https://api.example.test")
    with pytest.raises(ValueError):
        github_module.check_api_url("https://evil.test/user/repos")
    github_module.check_api_url("https://api.example.test/user/repos")
