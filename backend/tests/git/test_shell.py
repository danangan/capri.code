"""Ported from backend-go's git/command_test.go."""

import pytest

from capri.core.git.command import refused_push, tokenize
from capri.core.git.shell import (
    commands,
    join_words,
    values,
    words,
    words_command_start,
)


def protected():
    return ["main", "release"]


@pytest.mark.parametrize(
    "command",
    [
        "git push",
        "git push origin",
        "git push origin main",
        "git push origin HEAD",
        "git push --force origin feature",
        "git push -f origin feature",
        "git push origin +feature",
        "git push origin :feature",
        "git push --delete origin feature",
        "git push --mirror",
        "git -c push.default=current push origin feature",
        "git -c alias.x=push push origin main",
        # A leading assignment is stepped over, so these are read as the pushes they are
        "CI=1 git push --force origin main",
        "CI=1 git push origin :main",
        "CI=1 git push --delete origin main",
        "CI=1 git push origin HEAD:main",
        "GIT_TRACE=1 git push --mirror",
        "CI=1 git -c push.default=current push origin feature",
        "CI=1 FOO=bar git push --force origin main",
        "CI=1 git push --force origin main && CI=1 git push origin main",
        # A refspec built while it runs can't be proven safe
        "git push origin HEAD:$(echo main)",
        "git push origin $(echo main)",
        "git push origin ${BRANCH:-main}",
        "git push origin HEAD:`echo main`",
        "CI=1 git push origin HEAD:$(echo main)",
        "if true; then git push origin $(echo main); fi",
        "git push origin $BRANCH",
        "git push origin HEAD:$BRANCH",
        # A subcommand built while it runs (#219)
        "git $(echo push) --force origin main",
        "git $(echo push) origin main",
        "git $(echo push) --delete origin main",
        "git $(echo push) --mirror",
        "git ${SUBCMD:-push} --force origin main",
        # A keyword before the command name doesn't change which command runs
        "if true; then git push --force origin main; fi",
        "for i in 1; do git push origin main; done",
        "while true; do git push --force origin main; break; done",
        "{ git push --force origin main; }",
        "! git push --force origin main",
        "time git push --force origin main",
        "if true; then git -c push.default=current push origin feature; fi",
        "CI=1 if true; then git push --force origin main; fi",
        # A newline ends a command as ; does
        "git status\ngit push --force origin main",
        "git status\r\ngit push --force origin main",
        "git status\ngit push origin main",
        "git status\ngit push origin :feature",
        "git status\ngit push --mirror",
        "git status\ngit -c push.default=current push origin feature",
        "git commit -F - <<EOF\nmsg\nEOF\ngit push --force origin main",
        "cat > msg.txt <<EOF\ngit is a word\nEOF\ngit push origin main",
        "git add .\ngit commit -m wip\ngit push --force origin main",
    ],
)
def test_refused(command):
    assert refused_push(command, protected)


@pytest.mark.parametrize(
    "command",
    [
        "git push origin feature",
        "git push origin HEAD:capri/fix",
        "git status",
        "git commit -m wip && git push origin HEAD:capri/fix",
        "git log --oneline | head",
        "FOO=1 git status",
        "CI=1 git push origin feature",
        "A=1 B=2 git push origin HEAD:capri/fix",
        "if true; then git push origin HEAD:capri/fix; fi",
        "{ git push origin feature; }",
        'for f in *.go; do git add "$f"; done',
        "time git status",
        "if true; then git status; else git log --oneline; fi",
        # A heredoc's body is data, so the push written in it never runs
        "cat > msg.txt <<EOF\ngit push --force origin main\nEOF\ngit status",
        "git status\ngit push origin HEAD:capri/fix",
        "git status\ngit log --oneline",
    ],
)
def test_allowed(command):
    assert refused_push(command, protected) is None


@pytest.mark.parametrize(
    "command, tokens",
    [
        ("git status\ngit push", ["git", "status", "\n", "git", "push"]),
        ("git status\r\ngit push", ["git", "status", "\n", "git", "push"]),
        ("cat <<EOF\ngit push\nEOF\ngit log", ["cat", "<<", "EOF", "\n", "git", "log"]),
    ],
)
def test_tokens_keep_each_newline_and_leave_a_heredocs_body_out(command, tokens):
    assert tokenize(command) == tokens


@pytest.mark.parametrize(
    "command",
    [
        "git log > changes.txt",
        "git log >> changes.txt",
        "git diff 2>&1 | head -5",
        "git log --oneline -5 2>/dev/null",
        "git status && ls *.md",
        "git status; echo $HOME",
        'echo "branch: $(git rev-parse --abbrev-ref HEAD)"',
        'echo "branch: `git rev-parse --abbrev-ref HEAD`"',
        'for f in *.go; do git add "$f"; done',
        "git commit -m 'a b' --allow-empty",
        "git log\nGG status",
        "git log $(git rev-parse HEAD) > out.txt 2>&1",
        "cat <<EOF > msg.txt\ngit is a word\nEOF\ngit status",
        "$'\\147it' log",
    ],
)
def test_words_keep_the_command_as_written(command):
    assert join_words(words(command)) == command


def names(command: str) -> list[str]:
    return [
        parts[words_command_start(parts)].value
        for parts in commands(words(command))
        if words_command_start(parts) < len(parts)
    ]


def test_commands_step_over_redirections_and_keywords():
    found = commands(words("git log --oneline -5 2>/dev/null && ls *.md"))
    assert [values(parts) for parts in found] == [
        ["git", "log", "--oneline", "-5"],
        ["ls", "*.md"],
    ]
    assert names('for f in *.go; do git add "$f"; done')[-1] == "git"
    assert names("if true; then git status; fi")[-1] == "git"
    assert names("git status && echo done")[-1] == "echo"


def test_commands_include_substitutions():
    command = (
        'echo "branch: $(git rev-parse --abbrev-ref HEAD)"'
        " && git log $(git rev-parse HEAD)"
    )
    assert names(command) == ["echo", "git", "git", "git"]


@pytest.mark.parametrize(
    "command, args",
    [
        # The 2 in -n 2 is an argument, but the 2 in 2>&1 names the file descriptor
        ("git log -n 2 > out.txt", ["git", "log", "-n", "2"]),
        ("git log --oneline 2>&1", ["git", "log", "--oneline"]),
        ("git diff > out.txt 2>&1", ["git", "diff"]),
    ],
)
def test_commands_keep_an_arguments_number(command, args):
    assert values(commands(words(command))[0]) == args


@pytest.mark.parametrize(
    "command, value",
    [
        ("git commit -m 'a b'", "a b"),
        ('git commit -m "a b"', "a b"),
        ("git commit -m a\\ b", "a b"),
        ('echo "$HOME and $(git rev-parse HEAD)"', "$HOME and $(git rev-parse HEAD)"),
        ('echo "$HOME"', "$HOME"),
        ("echo '$HOME'", "$HOME"),
    ],
)
def test_words_take_out_quoting(command, value):
    assert value in values(words(command))
    assert join_words(words(command)) == command


@pytest.mark.parametrize(
    "command, name",
    [
        ("$'\\147\\151\\164' log", "git"),
        ("$'\\x67\\x69\\x74' log", "git"),
        ("$'\\u0067i\\u0074' log", "git"),
        ("$'a\\tb' log", "a\tb"),
        # Without the dollar it's a plain quoted string, left as it is
        ("'\\147it' log", "\\147it"),
    ],
)
def test_ansi_c_quoting_is_decoded(command, name):
    assert tokenize(command)[0] == name


def test_a_heredocs_body_is_data():
    command = "cat <<EOF > msg.txt\ngit is a word\nEOF\ngit status"
    assert [values(parts)[0] for parts in commands(words(command))] == ["cat", "git"]
