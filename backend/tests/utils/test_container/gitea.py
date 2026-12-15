from dataclasses import dataclass, field
from urllib.parse import quote

import httpx
from testcontainers.core.container import DockerContainer, ExecConfig
from testcontainers.core.wait_strategies import HttpWaitStrategy

from .base import BaseTestContainer


@dataclass(frozen=True)
class GiteaUser:
    username: str
    password: str
    email: str


@dataclass(frozen=True)
class GiteaTestContainerConfig:
    # Same image as docker-compose.yaml.
    image: str = "docker.io/gitea/gitea:1.24"
    admin: GiteaUser = GiteaUser("admin", "admin1234", "admin@localhost")
    """Site admin; owns repos created through it."""
    users: list[GiteaUser] = field(
        default_factory=lambda: [GiteaUser("agent", "agent1234", "agent@localhost")]
    )
    http_port: int = 3000
    """Non-admin users created at startup."""


class GiteaTestContainer(BaseTestContainer[GiteaTestContainerConfig]):
    """Gitea with its admin and `config.users` created, and API tokens on demand."""

    def __init__(self, config: GiteaTestContainerConfig | None = None):
        super().__init__(config or GiteaTestContainerConfig())
        self._tokens: dict[str, str] = {}

    def _create(self) -> DockerContainer:
        return (
            DockerContainer(self.config.image)
            .with_envs(
                GITEA__security__INSTALL_LOCK="true",
                GITEA__service__DISABLE_REGISTRATION="true",
            )
            .with_exposed_ports(self.config.http_port)
            .waiting_for(HttpWaitStrategy(self.config.http_port, "/api/healthz"))
        )

    def _on_started(self) -> None:
        self._tokens.clear()
        self._create_user(self.config.admin, admin=True)
        for user in self.config.users:
            self._create_user(user)

    def _create_user(self, user: GiteaUser, admin: bool = False) -> None:
        command = [
            "gitea", "admin", "user", "create",
            "--username", user.username,
            "--password", user.password,
            "--email", user.email,
            "--must-change-password=false",
        ]  # fmt: skip
        if admin:
            command.append("--admin")
        # Gitea refuses to run as root
        exit_code, output = self.container.exec(ExecConfig(command, user="git"))
        if exit_code != 0:
            raise RuntimeError(
                f"Failed to create Gitea user {user.username!r}: {output.decode()}"
            )

    def get_user(self, username: str | None = None) -> GiteaUser:
        """One of `config.users`, or the admin by default."""
        if not username or username == self.config.admin.username:
            return self.config.admin
        for user in self.config.users:
            if user.username == username:
                return user
        raise KeyError(f"No Gitea user {username!r} in this container's config")

    def get_url(self) -> str:
        """Gitea's web UI and API base."""
        port = self.container.get_exposed_port(self.config.http_port)
        return f"http://{self.get_host()}:{port}"

    def get_clone_url(self, owner: str, repo: str, username: str | None = None) -> str:
        """HTTP clone URL authenticated as `username` (admin by default)."""
        user = self.get_user(username)
        credentials = f"{quote(user.username, safe='')}:{quote(user.password, safe='')}"
        host = self.get_url().removeprefix("http://")
        return f"http://{credentials}@{host}/{owner}/{repo}.git"

    def get_token(self, username: str | None = None) -> str:
        """An all-scopes API token for `username` (admin by default), created once."""
        user = self.get_user(username)
        if user.username not in self._tokens:
            response = httpx.post(
                f"{self.get_url()}/api/v1/users/{user.username}/tokens",
                auth=(user.username, user.password),
                json={"name": "test-container", "scopes": ["all"]},
            )
            response.raise_for_status()
            self._tokens[user.username] = response.json()["sha1"]
        return self._tokens[user.username]

    def api(self, username: str | None = None) -> httpx.Client:
        """An API client (base `/api/v1`) authenticated as `username` (admin by default)."""
        return httpx.Client(
            base_url=f"{self.get_url()}/api/v1",
            headers={"Authorization": f"token {self.get_token(username)}"},
        )
