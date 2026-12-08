import pytest
import requests

from loom_code.core.agent.context import AgentContext
from loom_code.core.agent.tools.git import _refusal
from loom_code.core.git.command import refused_push

PROTECTED = {"main", "dev"}


def protected():
    return PROTECTED


@pytest.mark.parametrize(
    "command",
    [
        "git push --force origin agent/fix",
        "git push -f origin agent/fix",
        "git push -uf origin agent/fix",
        "git push --force-with-lease origin agent/fix",
        "git push --force-with-lease=agent/fix:abc origin agent/fix",
        "git push origin +agent/fix",
        "git push origin +HEAD:agent/fix",
        "git push origin --delete agent/old",
        "git push -d origin agent/old",
        "git push origin :agent/old",
        "git push origin :refs/tags/v1",
        "git push --mirror origin",
        "git push --all origin",
        "git push --prune origin agent/fix",
        "git push origin main",
        "git push origin HEAD:main",
        "git push origin agent/fix:refs/heads/dev",
        "git push -u origin dev",
        "git push -o ci.skip origin main",
        "git push",
        "git push origin",
        "git push -u origin HEAD",
        "git -C repo push origin main",
        "git -c user.name=a push origin main",
        "git add . && git commit -m wip && git push origin main",
        "git status; git push -f origin agent/fix",
        "echo ok || git push origin :agent/old",
        "(git push origin main)",
        "git -c alias.p=push p origin main",
        "git config alias.p 'push --force'",
        "git -c remote.origin.mirror=true push origin agent/fix",
        "git push origin -- main",
    ],
)
def test_refuses(command):
    assert refused_push(command, protected).startswith("Refused: ")


@pytest.mark.parametrize(
    "command",
    [
        "git push origin agent/fix",
        "git push -u origin agent/fix",
        "git push origin HEAD:agent/fix",
        "git push origin HEAD:refs/heads/agent/fix",
        "git push -o ci.skip origin agent/fix",
        "git push --set-upstream origin agent/fix",
        "git -C repo push origin agent/fix",
        "git checkout -b agent/fix && git commit -am fix && git push -u origin agent/fix",
        "git clone https://github.com/o/r.git . && git checkout main",
        "git fetch origin main && git log -1",
        "git branch -d agent/old",
        "git tag -d v1",
        "git config --get remote.origin.url",
        "echo 'git push --force origin main'",
        "git commit -m 'git push -f origin main'",
    ],
)
def test_allows(command):
    assert refused_push(command, protected) is None


def test_messages_say_what_was_refused():
    assert refused_push("git push origin main", protected) == (
        "Refused: a push to main, the base or default branch isn't allowed. Push your "
        "work to a new branch, such as `git push origin HEAD:agent/<short-name>`."
    )
    assert "force-pushing" in refused_push("git push -f origin x", protected)


def test_branches_are_only_looked_up_for_pushes():
    def fail():
        raise AssertionError("Not a push")

    assert (
        refused_push("git clone https://github.com/o/r.git . && git status", fail)
        is None
    )


class Helper:
    def __init__(self, default="trunk", error=None):
        self.default, self.error, self.calls = default, error, 0

    def default_branch(self, repo):
        self.calls += 1
        if self.error:
            raise self.error
        return self.default


def context(helper, base_branch="dev"):
    return AgentContext("id", "o/r", helper, None, base_branch)  # ty: ignore[invalid-argument-type]


def test_base_and_default_branches_are_protected():
    helper = Helper()
    assert _refusal(context(helper), "git push origin trunk", "o/r")
    assert _refusal(context(helper), "git push origin dev", "o/r")
    assert _refusal(context(helper, None), "git push origin agent/x", "o/r") is None
    command = "git push origin agent/a && git push origin agent/b"
    helper.calls = 0
    assert _refusal(context(helper), command, "o/r") is None
    assert helper.calls == 1


def test_a_failed_default_branch_lookup_refuses_the_push():
    helper = Helper(error=requests.ConnectionError("down"))
    assert _refusal(context(helper), "git push origin agent/x", "o/r") == (
        "Refused: couldn't look up the repository's default branch: down"
    )


def test_pushing_needs_a_repo():
    helper = Helper()
    assert "set repo" in _refusal(context(helper), "git push origin agent/x", "")
    assert _refusal(context(helper), "git clone https://github.com/o/r.git", "") is None
    assert helper.calls == 0
