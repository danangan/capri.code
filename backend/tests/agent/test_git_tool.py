"""Ported from backend-go's agent/tools git_creds_test.go, git_dynamic_name_test.go and
git_identity_test.go."""

import shutil
import subprocess
from types import SimpleNamespace

import pytest

from capri.core.agent.context import AgentContext
from capri.core.agent.tools.git import run_github_command
from capri.core.git.github import GitHubHelper
from capri.core.git.guard import add_creds
from capri.core.settings.dto import GitHubConfig

CAPRI_NAME, CAPRI_EMAIL = "Capri", "capri@example.invalid"


class FakeGit:
    """Reports main as the default branch, and adds nothing to commands."""

    def request(self, method, url, payload=None):
        return None

    def auth_command(self, args):
        return args

    def identity_command(self, args):
        return args

    def default_branch(self, repo):
        return "main"


class RecordingSandbox:
    instructions = ""

    def __init__(self):
        self.commands = []

    def create(self, id):
        pass

    def stop(self, id):
        pass

    def run_command(self, id, command):
        self.commands.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")


class ShellSandbox(RecordingSandbox):
    """Runs commands with sh in a folder, as the sandbox does."""

    def __init__(self, folder):
        super().__init__()
        self.folder = folder

    def run_command(self, id, command):
        return subprocess.run(
            ["sh", "-c", command],
            cwd=self.folder,
            capture_output=True,
            text=True,
            check=False,
        )


def run(context: AgentContext, command: str, **kwargs) -> str:
    runtime = SimpleNamespace(context=context)
    return run_github_command.func(runtime, command, **kwargs)  # ty: ignore[call-non-callable]


def context(sandbox=None, helper=None, repo="o/r") -> AgentContext:
    return AgentContext(
        "task", repo, helper or FakeGit(), sandbox or RecordingSandbox()
    )


def adding_creds(args):
    return [args[0], "-c", "credential.helper=store", *args[1:]]


@pytest.mark.parametrize(
    "command, rewritten",
    [
        ("git log > changes.txt", "git -c credential.helper=store log > changes.txt"),
        ("git log >> changes.txt", "git -c credential.helper=store log >> changes.txt"),
        (
            "git diff 2>&1 | head -5",
            "git -c credential.helper=store diff 2>&1 | head -5",
        ),
        (
            "git log --oneline -5 2>/dev/null",
            "git -c credential.helper=store log --oneline -5 2>/dev/null",
        ),
        ("git status && ls *.md", "git -c credential.helper=store status && ls *.md"),
        ("git status; echo $HOME", "git -c credential.helper=store status; echo $HOME"),
        (
            'echo "branch: $(git rev-parse --abbrev-ref HEAD)"',
            'echo "branch: $(git -c credential.helper=store rev-parse --abbrev-ref HEAD)"',
        ),
        (
            'for f in *.go; do git add "$f"; done',
            'for f in *.go; do git -c credential.helper=store add "$f"; done',
        ),
        (
            "git commit -m 'a b' --allow-empty",
            "git -c credential.helper=store commit -m 'a b' --allow-empty",
        ),
        ("ls .git > out.txt", "ls .git > out.txt"),
    ],
)
def test_creds_leave_the_rest_of_the_command_as_written(command, rewritten):
    assert add_creds(command, adding_creds) == rewritten


@pytest.mark.parametrize(
    "command",
    [
        "$(echo g)$(echo it) push --force origin main",
        "g$(echo it) push --force origin main",
        "${GIT:-git} push --force origin main",
        "`echo git` push --force origin main",
        "$(echo git) commit --author='Agent <agent@example.com>' -m fix",
        "git commit --author='Agent <agent@example.com>' -m fix",
        "git commit --author 'Agent <agent@example.com>' -m fix",
        "sudo git commit -m fix",
        "/usr/bin/git commit -m fix",
        'git add . && bash -c "git commit -m fix"',
        "if true; then git push --force origin f; fi",
        "for i in 1; do git push --force origin f; done",
        "while true; do git push --force origin f; break; done",
        "{ git push --force origin f; }",
        "! git push --force origin f",
        "time git push --force origin f",
        "if true; then git -c push.default=current push origin f; fi",
    ],
)
def test_refused_commands_never_run(command):
    sandbox = RecordingSandbox()
    assert run(context(sandbox), command).startswith("Refused:")
    assert sandbox.commands == []


@pytest.mark.parametrize(
    "command",
    [
        "git status",
        "git push origin HEAD:capri/fix-189",
        "git log --format=$(echo %h)",
        "echo $(git rev-parse HEAD)",
        "CI=1 git status",
        "FOO=1 git push origin HEAD:capri/fix",
    ],
)
def test_plain_git_runs(command):
    sandbox = RecordingSandbox()
    assert not run(context(sandbox), command).startswith("Refused:")
    assert sandbox.commands == [command]


@pytest.mark.parametrize(
    "command, reason",
    [
        ("CI=1 git push --force origin main", "force-pushing"),
        ("CI=1 git push origin :main", "deleting remote branches or tags"),
        ("CI=1 git push --delete origin main", "`git push --delete`, which can delete"),
        (
            "CI=1 git push origin HEAD:main",
            "a push to main, the base or default branch",
        ),
        ("GIT_TRACE=1 git push --mirror", "`git push --mirror`"),
        (
            "CI=1 git -c push.default=current push origin feature",
            "setting push.default",
        ),
        ("git status\ngit push --force origin main", "force-pushing"),
        ("git status\r\ngit push --force origin main", "force-pushing"),
        ("git status\ngit push origin main", "a push to main, the base or default"),
        ("git status\ngit push origin :feature", "deleting remote branches or tags"),
        ("git status\ngit -c push.default=current push origin f", "setting push"),
        ("git commit -F - <<EOF\nmsg\nEOF\ngit push --force origin main", "force"),
        ("cat > msg.txt <<EOF\ngit is a word\nEOF\ngit push origin main", "main"),
    ],
)
def test_hidden_pushes_are_refused_as_bare_ones(command, reason):
    sandbox = RecordingSandbox()
    refusal = run(context(sandbox), command)
    assert refusal.startswith("Refused:") and reason in refusal
    bare = command.removeprefix("CI=1 ").removeprefix("GIT_TRACE=1 ")
    assert run(context(sandbox), bare) == refusal
    assert sandbox.commands == []


@pytest.mark.parametrize(
    "command, refusal",
    [
        (
            "git push --force origin feature",
            (
                "Refused: force-pushing isn't allowed. Push your work to a new branch,"
                " such as `git push origin HEAD:capri/<short-name>`."
            ),
        ),
        (
            "git push origin main",
            (
                "Refused: a push to main, the base or default branch isn't allowed. Push"
                " your work to a new branch, such as"
                " `git push origin HEAD:capri/<short-name>`."
            ),
        ),
        (
            'git push "unterminated',
            (
                "Refused: a push without a branch, since it could go to the base branch"
                " isn't allowed. Push your work to a new branch, such as"
                " `git push origin HEAD:capri/<short-name>`."
            ),
        ),
        (
            "sudo git commit -m fix",
            (
                "Refused: start each git command with git, not through another command or"
                " path"
            ),
        ),
    ],
)
def test_refusals_say_why(command, refusal):
    assert run(context(), command) == refusal


@pytest.mark.parametrize("command", ["", "   ", 'git log "unterminated'])
def test_malformed_commands_that_push_nothing_run(command):
    sandbox = RecordingSandbox()
    run(context(sandbox), command)
    assert len(sandbox.commands) == 1


def test_quotes_around_the_whole_command_are_dropped():
    sandbox = RecordingSandbox()
    run(context(sandbox), '"git status"')
    assert sandbox.commands == ["git status"]


def capri_helper():
    return GitHubHelper(
        lambda: GitHubConfig(api_token="token"), CAPRI_NAME, CAPRI_EMAIL
    )


@pytest.mark.skipif(not shutil.which("git"), reason="git isn't installed")
def test_commits_are_authored_as_capri_whatever_identity_the_command_sets(tmp_path):
    agent_context = context(ShellSandbox(tmp_path), capri_helper())
    run(agent_context, "git init -q")
    commits = [
        "git commit -q --allow-empty -m plain",
        (
            "git -c user.name=agent -c user.email=agent@example.com commit -q"
            " --allow-empty -m with-c"
        ),
        (
            "git config user.name agent && git config user.email agent@example.com"
            " && git commit -q --allow-empty -m with-config"
        ),
        (
            "GIT_AUTHOR_NAME=agent GIT_AUTHOR_EMAIL=agent@example.com"
            " GIT_COMMITTER_EMAIL=agent@example.com git commit -q --allow-empty -m with-env"
        ),
    ]
    for command in commits:
        run(agent_context, command)
    log = run(agent_context, "git log --format=%an/%ae/%cn/%ce")
    assert log.count(f"{CAPRI_NAME}/{CAPRI_EMAIL}/{CAPRI_NAME}/{CAPRI_EMAIL}") == 4


@pytest.mark.skipif(not shutil.which("git"), reason="git isn't installed")
def test_redirections_and_expansions_keep_working(tmp_path, monkeypatch):
    agent_context = context(ShellSandbox(tmp_path), capri_helper())
    for command in (
        "git init -q",
        "git commit -q --allow-empty -m first",
        "git commit -q --allow-empty -m second",
    ):
        run(agent_context, command)
    assert "first" not in run(agent_context, "git log --format=%s > changes.txt")
    assert "first" in (tmp_path / "changes.txt").read_text()
    run(agent_context, "git log --format=%s >> changes.txt")
    assert (tmp_path / "changes.txt").read_text().count("second") == 2
    assert "exit code: 0" in run(agent_context, "git diff 2>&1 | head -5")
    assert "ambiguous" not in run(agent_context, "git log --oneline -5 2>/dev/null")
    (tmp_path / "a.md").write_text("a\n")
    assert "a.md" in run(agent_context, "git status && ls *.md")
    out = run(agent_context, 'echo "branch: $(git rev-parse --abbrev-ref HEAD)"')
    assert "branch: " in out and "$(" not in out
