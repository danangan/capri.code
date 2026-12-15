import base64
import json
from collections.abc import Callable
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx

from ..settings.dto import GitHubConfig
from .command import with_identity
from .dto import Repository

BASE_URL = "https://api.github.com"
TIMEOUT_SECONDS = 30
MAX_BODY_BYTES = 50 << 20


class GitHubUnavailableError(Exception):
    pass


class ForeignURLError(ValueError):
    pass


def check_api_url(url: str) -> str:
    """The model chooses the URL, so this keeps the token from being sent anywhere
    but the API, e.g. by a prompt injection."""
    try:
        parts = urlsplit(url)
        base = urlsplit(BASE_URL)
        same = (parts.scheme, parts.hostname, parts.port) == (
            base.scheme,
            base.hostname,
            base.port,
        )
    except ValueError:
        same = False
    if not same or parts.username is not None or "@" in parts.netloc:
        raise ForeignURLError(f"Only {BASE_URL} URLs are allowed, not {url}")
    return url


class GitHubHelper:
    """Implements GitHelperProtocol with a personal access token."""

    def __init__(
        self,
        get_config: Callable[[], GitHubConfig],
        author_name: str,
        author_email: str,
        transport: httpx.BaseTransport | None = None,
    ):
        self._get_config = get_config
        self._author_name = author_name
        self._author_email = author_email
        self._transport = transport

    def token(self) -> str:
        return self._get_config().api_token.get_secret_value()

    def _client(self) -> httpx.Client:
        # Redirects are followed by hand, so each one's URL is checked first
        return httpx.Client(
            timeout=TIMEOUT_SECONDS, follow_redirects=False, transport=self._transport
        )

    def _get_pages(self, url: str) -> list[Any]:
        # Before the token is read, which it then never leaves the API with
        check_api_url(url)
        token = self.token()
        pages = []
        next_url = f"{url}?per_page=100"
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
        }
        with self._client() as client:
            while next_url:
                check_api_url(next_url)
                response = client.get(next_url, headers=headers)
                body = response.content[:MAX_BODY_BYTES]
                if 300 <= response.status_code < 400:
                    if not (location := response.headers.get("Location")):
                        raise ValueError("redirect with no Location header")
                    next_url = urljoin(next_url, location)
                    continue
                if response.status_code >= 400:
                    raise ValueError(
                        f"HTTP {response.status_code}: {body.decode(errors='replace')}"
                    )
                pages.append(json.loads(body))
                next_url = _next_link(response.headers.get("Link", ""))
        return pages

    def list_repositories(self) -> list[Repository]:
        """The repos the token's user can access, including organization repos."""
        try:
            pages = self._get_pages(f"{BASE_URL}/user/repos")
        except Exception as e:
            raise GitHubUnavailableError(str(e)) from e
        repos = [
            Repository(
                full_name=repo["full_name"], default_branch=repo["default_branch"]
            )
            for page in pages
            if isinstance(page, list)
            for repo in page
            if _is_usable(repo)
        ]
        return sorted(repos, key=lambda repo: repo.full_name.lower())

    def identity_command(self, args: list[str]) -> list[str]:
        """Adds the author identity to a `git ...` argv."""
        return with_identity(self._author_name, self._author_email, args)

    def auth_command(self, args: list[str]) -> list[str]:
        """Adds credentials and the author identity to a `git ...` argv."""
        basic = base64.b64encode(f"x-access-token:{self.token()}".encode()).decode()
        header = f"http.https://github.com/.extraheader=AUTHORIZATION: basic {basic}"
        return self.identity_command([args[0], "-c", header, *args[1:]])

    def request(self, method: str, url: str, payload: Any = None) -> Any:
        """The response's JSON. A response without JSON, such as a log download's
        redirect, is reported as its status, text and Location."""
        check_api_url(url)
        token = self.token()
        content = None if payload is None else json.dumps(payload).encode()
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
        }
        with self._client() as client:
            response = client.request(method, url, headers=headers, content=content)
        data = response.content[:MAX_BODY_BYTES]
        text = data.decode(errors="replace")
        if response.status_code >= 400:
            raise ValueError(f"HTTP {response.status_code}: {text}")
        try:
            return json.loads(data)
        except ValueError:
            result: dict = {"status": response.status_code, "response": text}
            if location := response.headers.get("Location"):
                result["location"] = location
            return result

    def default_branch(self, repo: str) -> str:
        result = self.request("GET", f"{BASE_URL}/repos/{repo}")
        if not isinstance(result, dict):
            raise TypeError("unexpected response from GitHub")
        if not (branch := result.get("default_branch")):
            raise ValueError("GitHub didn't report a default branch")
        return branch


def _is_usable(repo: Any) -> bool:
    return (
        isinstance(repo, dict)
        and isinstance(repo.get("full_name"), str)
        and isinstance(repo.get("default_branch"), str)
        and not repo.get("archived")
        and not repo.get("disabled")
    )


def _next_link(header: str) -> str:
    for part in header.split(","):
        sections = part.split(";")
        if len(sections) >= 2 and sections[1].strip() == 'rel="next"':
            return sections[0].strip().strip("<>")
    return ""
