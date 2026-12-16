import base64

import requests
from utils.test_container import GiteaTestContainer

from capri.core.git.command import with_identity


class GiteaHelper:
    """Implements GitHelperProtocol against a GiteaTestContainer, acting as `username`."""

    def __init__(
        self,
        gitea: GiteaTestContainer,
        username: str,
        git_base_url: str,
        author_name: str = "capri",
        author_email: str = "capri@localhost",
    ):
        self._gitea = gitea
        self._username = username
        self._git_base_url = git_base_url.rstrip("/")
        self._author_name = author_name
        self._author_email = author_email

    def identity_command(self, args: list[str]) -> list[str]:
        return with_identity(self._author_name, self._author_email, args)

    def auth_command(self, args: list[str]) -> list[str]:
        token = self._gitea.get_token(self._username)
        basic = base64.b64encode(f"{self._username}:{token}".encode()).decode()
        header = f"http.{self._git_base_url}/.extraheader=AUTHORIZATION: basic {basic}"
        return self.identity_command([args[0], "-c", header, *args[1:]])

    def request(self, method: str, url: str, payload: dict | None) -> dict:
        resp = requests.request(
            method,
            url,
            headers={"Authorization": f"token {self._gitea.get_token(self._username)}"},
            json=payload,
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json()

    def default_branch(self, repo: str) -> str:
        url = f"{self._gitea.get_url()}/api/v1/repos/{repo}"
        return self.request("GET", url, None)["default_branch"]
