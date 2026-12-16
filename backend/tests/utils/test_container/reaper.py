"""Removes this process's testcontainers when it exits, even if it's killed.

Fixture teardown isn't enough: pytest-xdist SIGKILLs workers that take over 10s to
shut down, e.g. while they're stopping a Lima VM.
"""

import subprocess
import sys
from functools import cache

import docker
from docker.errors import APIError
from testcontainers.core.labels import LABEL_SESSION_ID, SESSION_ID


@cache  # Also keeps the Popen alive: garbage collecting it would close the pipe
def start_reaper() -> subprocess.Popen:
    """DOCKER_HOST must already be set."""
    return subprocess.Popen(
        [sys.executable, __file__, f"{LABEL_SESSION_ID}={SESSION_ID}"],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        # Keeps Ctrl+C from killing the reaper too
        start_new_session=True,
    )


def _reap(label: str) -> None:
    # Nothing is ever written: this returns when the OS closes the parent's end
    sys.stdin.buffer.read()
    client = docker.from_env()
    for container in client.containers.list(
        all=True, filters={"label": label}, ignore_removed=True
    ):
        try:
            container.remove(force=True, v=True)
        except APIError:
            # Don't let one failure, e.g. already removed, keep the others
            continue


if __name__ == "__main__":
    _reap(sys.argv[1])
