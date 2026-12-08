import os
import shutil
import subprocess
from abc import ABC, abstractmethod
from functools import cache
from typing import Self

from testcontainers.core.container import DockerContainer

from .reaper import start_reaper


@cache
def _setup_container_runtime() -> None:
    # Check in cascading order, first check if docker is and running
    if shutil.which("docker"):
        socket = "/var/run/docker.sock"
    elif shutil.which("podman"):
        try:
            socket = subprocess.run(
                [
                    "podman",
                    "machine",
                    "inspect",
                    "--format",
                    "{{.ConnectionInfo.PodmanSocket.Path}}",
                ],
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
        except (OSError, subprocess.CalledProcessError) as e:
            raise RuntimeError(
                "Failed to setup container runtime, make sure your container runtime is running"
            ) from e
    else:
        raise RuntimeError(
            "No running container runtime detected. Please run your container runtime."
        )

    os.environ["DOCKER_HOST"] = f"unix://{socket}"

    # Ryuk doesn't work with Podman, so our own reaper replaces it for both runtimes
    os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")
    start_reaper()


class BaseTestContainer[Config](ABC):
    """Shared lifecycle: an idempotent start(), stop(), and use as a context manager."""

    def __init__(self, config: Config):
        self.config = config
        self._container: DockerContainer | None = None

    @abstractmethod
    def _create(self) -> DockerContainer:
        """Builds the (not yet started) container from `self.config`."""

    def _on_started(self) -> None:
        """Runs once after the container is ready."""

    def start(self) -> Self:
        if self._container is None:
            _setup_container_runtime()
            container: DockerContainer = self._create()
            try:
                container.start()
                self._container = container
                self._on_started()
            except BaseException:
                self._container = None
                container.stop()
                raise
        return self

    def stop(self) -> None:
        started, self._container = self._container, None
        if started is not None:
            started.stop()

    def __enter__(self) -> Self:
        return self.start()

    def __exit__(self, *_) -> None:
        self.stop()

    @property
    def container(self) -> DockerContainer:
        if self._container is None:
            raise RuntimeError("Testcontainer is not ready, call start() first")
        return self._container

    def get_host(self) -> str:
        return self.container.get_container_host_ip()
