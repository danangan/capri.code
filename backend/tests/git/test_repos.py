import base64
import json

import pytest
import requests

from loom_code.core.git.github import BASE_URL, GitHubHelper, GitHubUnavailableError
from loom_code.core.settings.dto import GitHubConfig

USER_REPOSITORIES = f"{BASE_URL}/user/repos"


def repo(name: str, branch: str = "main", **flags) -> dict:
    return {
        "full_name": name,
        "default_branch": branch,
        "archived": False,
        "disabled": False,
    } | flags


def response(body, next_url: str | None = None, status: int = 200):
    resp = requests.Response()
    resp.status_code = status
    resp._content = json.dumps(body).encode()
    if next_url:
        resp.headers["Link"] = f'<{next_url}>; rel="next"'
    return resp


@pytest.fixture
def github(user_config_store):
    user_config_store.save_github(GitHubConfig(api_token="ghp_token"))
    return GitHubHelper(user_config_store.get_github, "name", "email")


def test_lists_repos_across_pages(github, monkeypatch):
    responses = {
        f"{USER_REPOSITORIES}?per_page=100": response(
            [repo("org/zeta"), repo("org/old", archived=True)],
            next_url=f"{USER_REPOSITORIES}?page=2",
        ),
        f"{USER_REPOSITORIES}?page=2": response(
            [repo("me/Beta", "master"), repo("me/off", disabled=True)]
        ),
    }

    def fake_request(method, url, headers, **kwargs):
        assert headers["Authorization"] == "Bearer ghp_token"
        return responses.pop(url)

    monkeypatch.setattr(requests, "request", fake_request)

    repos = [(r.full_name, r.default_branch) for r in github.list_repositories()]
    assert repos == [("me/Beta", "master"), ("org/zeta", "main")]
    assert not responses


def test_wraps_github_errors(github, monkeypatch):
    monkeypatch.setattr(
        requests, "request", lambda *args, **kwargs: response({}, status=401)
    )
    with pytest.raises(GitHubUnavailableError, match="401"):
        github.list_repositories()


def test_token_authenticates_git_and_the_api(github, monkeypatch):
    seen = []

    def fake_request(method, url, headers, **kwargs):
        seen.append((method, url, headers["Authorization"]))
        return response({"default_branch": "main"})

    monkeypatch.setattr(requests, "request", fake_request)

    command = github.auth_command(["git", "push", "origin", "agent/x"])
    basic = base64.b64encode(b"x-access-token:ghp_token").decode()
    assert command[2] == (
        f"http.https://github.com/.extraheader=AUTHORIZATION: basic {basic}"
    )
    assert github.default_branch("owner/repo") == "main"
    assert seen == [("GET", f"{BASE_URL}/repos/owner/repo", "Bearer ghp_token")]


def test_reports_missing_settings(user_config_store):
    github = GitHubHelper(user_config_store.get_github, "name", "email")
    with pytest.raises(GitHubUnavailableError, match="Settings"):
        github.list_repositories()


def test_uses_a_new_token_without_a_restart(github, monkeypatch, user_config_store):
    tokens = []

    def fake_request(method, url, headers, **kwargs):
        tokens.append(headers["Authorization"])
        return response({})

    monkeypatch.setattr(requests, "request", fake_request)
    for token in ("ghp_1", "ghp_2"):
        user_config_store.save_github(GitHubConfig(api_token=token))
        github.request("GET", f"{BASE_URL}/user", None)
    assert tokens == ["Bearer ghp_1", "Bearer ghp_2"]


def test_repos_endpoint(client):
    response = client.get("/repos")
    assert response.status_code == 200
    assert response.json() == [{"full_name": "owner/repo", "default_branch": "master"}]


def test_repos_endpoint_reports_github_failure(client, git_client):
    git_client.error = "401 Unauthorized"
    response = client.get("/repos")
    assert response.status_code == 502
    assert response.json()["detail"] == "Could not list repositories: 401 Unauthorized"
