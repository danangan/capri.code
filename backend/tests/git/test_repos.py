import base64

import httpx
import pytest

from capri.core.git.github import BASE_URL, GitHubHelper, GitHubUnavailableError
from capri.core.settings.dto import GitHubConfig

USER_REPOSITORIES = f"{BASE_URL}/user/repos"


def repo(name: str, branch: str = "main", **flags) -> dict:
    return {
        "full_name": name,
        "default_branch": branch,
        "archived": False,
        "disabled": False,
    } | flags


def respond(handler):
    """A GitHubHelper whose requests `handler` answers."""

    def answer(request: httpx.Request):
        assert request.headers["Authorization"] == "Bearer ghp_token"
        return handler(str(request.url))

    return answer


def page(body, next_url: str | None = None, status: int = 200):
    headers = {"Link": f'<{next_url}>; rel="next"'} if next_url else {}
    return httpx.Response(status, json=body, headers=headers)


@pytest.fixture
def github(user_config_store):
    user_config_store.save_github(GitHubConfig(api_token="ghp_token"))

    def with_handler(handler):
        return GitHubHelper(
            user_config_store.get_github,
            "name",
            "email",
            transport=httpx.MockTransport(respond(handler)),
        )

    return with_handler


def test_lists_repos_across_pages(github):
    responses = {
        f"{USER_REPOSITORIES}?per_page=100": page(
            [repo("org/zeta"), repo("org/old", archived=True)],
            next_url=f"{USER_REPOSITORIES}?page=2",
        ),
        f"{USER_REPOSITORIES}?page=2": page(
            [repo("me/Beta", "master"), repo("me/off", disabled=True)]
        ),
    }
    helper = github(responses.pop)
    repos = [(r.full_name, r.default_branch) for r in helper.list_repositories()]
    assert repos == [("me/Beta", "master"), ("org/zeta", "main")]
    assert not responses


def test_wraps_github_errors(github):
    helper = github(lambda url: page({}, status=401))
    with pytest.raises(GitHubUnavailableError, match="HTTP 401"):
        helper.list_repositories()


def test_token_authenticates_git_and_the_api(github):
    seen = []

    def handler(url):
        seen.append(url)
        return page({"default_branch": "main"})

    helper = github(handler)
    command = helper.auth_command(["git", "push", "origin", "capri/x"])
    basic = base64.b64encode(b"x-access-token:ghp_token").decode()
    assert command == [
        "env",
        "GIT_AUTHOR_NAME=name",
        "GIT_AUTHOR_EMAIL=email",
        "GIT_COMMITTER_NAME=name",
        "GIT_COMMITTER_EMAIL=email",
        "git",
        "-c",
        f"http.https://github.com/.extraheader=AUTHORIZATION: basic {basic}",
        "push",
        "origin",
        "capri/x",
    ]
    assert helper.default_branch("owner/repo") == "main"
    assert seen == [f"{BASE_URL}/repos/owner/repo"]


def test_reports_missing_settings(user_config_store):
    github = GitHubHelper(user_config_store.get_github, "name", "email")
    with pytest.raises(GitHubUnavailableError, match="Settings"):
        github.list_repositories()


def test_uses_a_new_token_without_a_restart(user_config_store):
    tokens = []

    def handler(request: httpx.Request):
        tokens.append(request.headers["Authorization"])
        return httpx.Response(200, json={})

    helper = GitHubHelper(
        user_config_store.get_github,
        "name",
        "email",
        transport=httpx.MockTransport(handler),
    )
    for token in ("ghp_1", "ghp_2"):
        user_config_store.save_github(GitHubConfig(api_token=token))
        helper.request("GET", f"{BASE_URL}/user")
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
