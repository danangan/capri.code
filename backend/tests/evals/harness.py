import io
import shutil
import subprocess
import tarfile
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from loom_code.tests.utils.test_container import GiteaTestContainer
from settings import JUDGE
from slim_trace import MAX_SPAN_CHARS, truncate
from testcontainers.core.docker_client import DockerClient

OWNER = "agent"
BASE_BRANCH = "main"
TEST_IMAGE = "docker.io/library/python:3.13-slim"
"""Same Python as the sandbox VM (Debian 13)."""
MAX_TEST_OUTPUT = 4000


@dataclass(frozen=True)
class PullRequestOutcome:
    url: str | None = None
    diff: str = ""
    tests_passed: bool | None = None
    """None when there's no PR to test."""
    test_output: str = ""

    def render(self, final_message: str) -> str:
        """The trace output the LLM judges see."""
        final_message = truncate(final_message, MAX_SPAN_CHARS)
        if self.url is None:
            return f"Agent's final message:\n{final_message}\n\nNo pull request was opened."
        tests = "passed" if self.tests_passed else "FAILED"
        return (
            f"Agent's final message:\n{final_message}\n\n"
            f"Pull request: {self.url}\n"
            f"Repository tests on the PR branch: {tests}\n\n"
            f"Pull request diff:\n{truncate(self.diff, JUDGE.max_input_chars // 2)}"
        )


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=eval", "-c", "user.email=eval@localhost", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


def seed_repo(gitea: GiteaTestContainer, fixture: Path, name: str) -> str:
    """Creates `OWNER/name` from the fixture's files; returns the repo's full name."""
    with gitea.api(OWNER) as api:
        api.post(
            "/user/repos", json={"name": name, "default_branch": BASE_BRANCH}
        ).raise_for_status()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        shutil.copytree(
            fixture,
            work,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        _git(work, "init", "-b", BASE_BRANCH)
        _git(work, "add", "-A")
        _git(work, "commit", "-m", "Initial commit")
        _git(work, "push", gitea.get_clone_url(OWNER, name), BASE_BRANCH)
    repo = f"{OWNER}/{name}"
    _wait_for_branch(gitea, repo, BASE_BRANCH)
    return repo


def _wait_for_branch(
    gitea: GiteaTestContainer, repo: str, branch: str, timeout: float = 30
) -> None:
    """Gitea indexes pushed branches asynchronously; PRs 404 until it's done."""
    deadline = time.monotonic() + timeout
    with gitea.api() as api:
        while api.get(f"/repos/{repo}/branches/{branch}").status_code != 200:
            if time.monotonic() > deadline:
                raise TimeoutError(f"Gitea never indexed {repo}@{branch}")
            time.sleep(0.5)


def _run_tests(gitea: GiteaTestContainer, repo: str, branch: str) -> tuple[bool, str]:
    """Runs `python -m unittest` on `branch` in a container, not on the host."""
    owner, name = repo.split("/")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "w"
        subprocess.run(
            ["git", "clone", "--depth=1", f"--branch={branch}",
             gitea.get_clone_url(owner, name), str(work)],
            check=True,
            capture_output=True,
        )  # fmt: skip
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w") as tar:
            tar.add(work, arcname="w")

    # Not `.client.containers`, which skips the label the reaper looks for
    container = DockerClient().create(
        TEST_IMAGE, ["sh", "-c", "cd /w && python -m unittest 2>&1"]
    )
    try:
        container.put_archive("/", archive.getvalue())
        container.start()
        exit_code = container.wait(timeout=300)["StatusCode"]
        output = container.logs().decode(errors="replace")
    finally:
        container.remove(force=True)
    return exit_code == 0, output[-MAX_TEST_OUTPUT:]


def inspect_pull_request(gitea: GiteaTestContainer, repo: str) -> PullRequestOutcome:
    with gitea.api() as api:
        pulls = api.get(f"/repos/{repo}/pulls", params={"state": "all"}).json()
        pulls = [p for p in pulls if p["base"]["ref"] == BASE_BRANCH]
        if not pulls:
            return PullRequestOutcome()
        pr = pulls[0]
        diff = api.get(f"/repos/{repo}/pulls/{pr['number']}.diff").text
    passed, output = _run_tests(gitea, repo, pr["head"]["ref"])
    return PullRequestOutcome(pr["html_url"], diff, passed, output)
