import base64

import requests
from loom_code.tests.utils.test_container import GiteaTestContainer


class GiteaHelper:
    """Implements GitHelperProtocol against a GiteaTestContainer, acting as `username`."""

    def __init__(
        self,
        gitea: GiteaTestContainer,
        username: str,
        git_base_url: str,
        author_name: str = "loom-code",
        author_email: str = "loom-code@localhost",
    ):
        self._gitea = gitea
        self._username = username
        self._git_base_url = git_base_url.rstrip("/")
        self._author_args = [
            "-c",
            f"user.name={author_name}",
            "-c",
            f"user.email={author_email}",
        ]

    def auth_command(self, args: list[str]) -> list[str]:
        token = self._gitea.get_token(self._username)
        basic = base64.b64encode(f"{self._username}:{token}".encode()).decode()
        return [
            args[0],
            "-c",
            f"http.{self._git_base_url}/.extraheader=AUTHORIZATION: basic {basic}",
            *self._author_args,
            *args[1:],
        ]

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
