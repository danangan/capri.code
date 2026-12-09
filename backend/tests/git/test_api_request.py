import json

import pytest
import requests

from capri.core.git.github import BASE_URL, GitHubHelper
from capri.core.settings.dto import GitHubConfig


@pytest.fixture
def github(user_config_store):
    user_config_store.save_github(GitHubConfig(api_token="ghp_token"))
    return GitHubHelper(user_config_store.get_github, "name", "email")


def respond(monkeypatch, status: int, body: bytes = b"", headers: dict | None = None):
    resp = requests.Response()
    resp.status_code = status
    resp._content = body
    resp.headers.update(headers or {})
    monkeypatch.setattr(requests, "request", lambda *args, **kwargs: resp)


def test_json_responses_are_returned_parsed(github, monkeypatch):
    respond(monkeypatch, 200, json.dumps({"ok": True}).encode())
    assert github.request("GET", f"{BASE_URL}/repos/o/r", None) == {"ok": True}


def test_empty_bodies_report_the_status_instead_of_failing(github, monkeypatch):
    respond(monkeypatch, 204)
    url = f"{BASE_URL}/repos/o/r/actions/workflows/1/dispatches"
    assert github.request("POST", url, None) == {"status": 204, "response": ""}


def test_redirects_report_where_they_point(github, monkeypatch):
    respond(monkeypatch, 302, headers={"Location": "https://objects.example/logs"})
    url = f"{BASE_URL}/repos/o/r/actions/jobs/1/logs"
    assert github.request("GET", url, None) == {
        "status": 302,
        "response": "",
        "location": "https://objects.example/logs",
    }


def test_non_json_bodies_are_returned_as_text(github, monkeypatch):
    respond(monkeypatch, 200, b"plain logs")
    assert github.request("GET", f"{BASE_URL}/x", None) == {
        "status": 200,
        "response": "plain logs",
    }
