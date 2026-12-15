import base64
from collections.abc import Callable, Iterator
from typing import Any
from urllib.parse import urlsplit

import requests

from ..settings.dto import GitHubConfig
from ..settings.store import NotConfiguredError
from .dto import Repository

BASE_URL = "https://api.github.com"


class GitHubUnavailableError(Exception):
    pass


class ForeignURLError(ValueError):
    pass


def check_api_url(url: str) -> str:
    """The model chooses the URL, so this keeps the token from being sent anywhere
    but the API, e.g. by a prompt injection."""
    parts, base = urlsplit(url), urlsplit(BASE_URL)
    if (parts.scheme, parts.netloc) != (base.scheme, base.netloc) or parts.username:
        raise ForeignURLError(f"Only {BASE_URL} URLs are allowed, not {url}")
    return url


class GitHubHelper:
    """Implements GitHelperProtocol with a personal access token."""

    def __init__(
        self,
        get_config: Callable[[], GitHubConfig],
        author_name: str,
        author_email: str,
    ):
        self._get_config = get_config
        self._author_args = [
            "-c",
            f"user.name={author_name}",
            "-c",
            f"user.email={author_email}",
        ]

    def _token(self) -> str:
        return self._get_config().api_token.get_secret_value()

    def _get_pages(self, url: str) -> Iterator[Any]:
        token = self._token()
        next_url: str | None = f"{url}?per_page=100"
        while next_url:
            resp = requests.request(
                "GET",
                next_url,
                headers={
                    "Accept": "application/vnd.github+json",
                    "Authorization": f"Bearer {token}",
                },
                timeout=30,
            )
            resp.raise_for_status()
            yield resp.json()
            next_url = resp.links.get("next", {}).get("url")

    def list_repositories(self) -> list[Repository]:
        """Lists the repos the token's user can access, including organization repos."""
        try:
            repos = [
                Repository.model_validate(repo)
                for page in self._get_pages(f"{BASE_URL}/user/repos")
                for repo in page
                if not (repo["archived"] or repo["disabled"])
            ]
        except (requests.RequestException, NotConfiguredError) as e:
            raise GitHubUnavailableError(str(e)) from e
        return sorted(repos, key=lambda repo: repo.full_name.lower())

    def auth_command(self, args: list[str]) -> list[str]:
        basic = base64.b64encode(f"x-access-token:{self._token()}".encode()).decode()
        return [
            args[0],
            "-c",
            f"http.https://github.com/.extraheader=AUTHORIZATION: basic {basic}",
            *self._author_args,
            *args[1:],
        ]

    def request(self, method: str, url: str, payload: dict | None) -> dict:
        resp = requests.request(
            method,
            check_api_url(url),
            headers={
                "Authorization": f"Bearer {self._token()}",
                "Accept": "application/vnd.github+json",
            },
            json=payload,
            timeout=30,
            allow_redirects=False,
        )
        resp.raise_for_status()
        try:
            return resp.json()
        except requests.exceptions.JSONDecodeError:
            # Some endpoints answer without JSON, such as the log download's
            # redirect with an empty body. Report that instead of failing.
            result = {"status": resp.status_code, "response": resp.text}
            if location := resp.headers.get("Location"):
                result["location"] = location
            return result

    def default_branch(self, repo: str) -> str:
        return self.request("GET", f"{BASE_URL}/repos/{repo}", None)["default_branch"]
