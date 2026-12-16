"""What run_github_command does to a command before it runs: refuses git run any way
but directly, and adds Capri's identity, and credentials, to each git command. Ported
from backend-go's agent/tools/git.go."""

import re
from collections.abc import Callable

from .shell import Word, command_words, commands, join_words, values, words
from .shell import words_command_start as command_start

# git as a word, but not .git, .github or my-git
_GIT_WORD = re.compile(r"(^|[^\w.-])git(\W|$)")
NESTED_READINGS = 5
"""How many times a command's words are read again. Each reading takes out a layer of
quoting, so a name nested deeper than this is refused."""
_SAFE = re.compile(r"^[A-Za-z0-9_@%+=:,./-]+$")


def add_creds(command: str, auth: Callable[[list[str]], list[str]]) -> str:
    """Applies auth to each `git` command in a (possibly chained) command, leaving the
    rest as it was written, so redirections, globs, variables, `$(...)` and other
    commands keep working. Only a git command's name changes, into the words auth adds
    in front of its arguments."""
    parts = words(command)
    _add_creds(parts, auth)
    return join_words(parts)


def _add_creds(parts: list[Word], auth: Callable[[list[str]], list[str]]):
    for indices in command_words(parts):
        command = [parts[i] for i in indices]
        name = command_start(command)
        if name == len(command) or command[name].value != "git":
            continue
        args = values(command[name:])
        with_creds = auth(args)
        tail = args[1:]
        if (
            len(with_creds) < len(tail)
            or with_creds[len(with_creds) - len(tail) :] != tail
        ):
            raise ValueError(f'auth rewrote the arguments of "{args[0]}"')
        before = with_creds[: len(with_creds) - len(tail)]
        if not before:
            # Nothing to add, such as when the credentials are already there
            continue
        word = parts[indices[name]]
        word.text = " ".join(shell_quote(arg) for arg in before)
        word.substs = []
    for word in parts:
        for start, end in reversed(word.substs):
            inner = add_creds(word.text[start:end], auth)
            word.text = word.text[:start] + inner + word.text[end:]


def shell_quote(value: str) -> str:
    if not value:
        return "''"
    if _SAFE.match(value):
        return value
    return "'" + value.replace("'", "'\\''") + "'"


def _shell_words(command: str) -> list[str]:
    """The words as the shell reads them: quotes and escapes taken out, and each
    `$(...)` kept in its word."""
    return [w.text if w.operator or w.raw else w.value for w in words(command)]


def _mentions_git(parts: list[str]) -> bool:
    """Whether the words may run git, however its name is spelled: `g"i"t` and `'g'it`
    are git once the shell takes their quotes out. A word can hold a command the shell
    runs with another layer of quotes taken out, as in `bash -c "g'i't push"`, so the
    words are read again until that changes nothing."""
    joined = " ".join(parts)
    for _ in range(NESTED_READINGS):
        if _GIT_WORD.search(joined):
            return True
        again = " ".join(_shell_words(joined))
        if again == joined:
            return False
        joined = again
    return True


def identity_refusal(command: str) -> str | None:
    """Refuses what could commit as someone other than Capri: --author, and git run any
    way but directly, such as sudo git, /usr/bin/git or bash -c "git ...". A git inside a
    $(...) runs as its own command, so it's checked, not refused."""
    for command_parts in commands(words(command)):
        start = command_start(command_parts)
        if start == len(command_parts):
            continue
        args = values(command_parts[start:])
        if args[0] == "git":
            if any(a == "--author" or a.startswith("--author=") for a in args[1:]):
                return "Refused: commits are authored as Capri, so don't pass --author"
            continue
        # A name built while it runs can be git: `$(echo g)$(echo it)`, `g$(echo it)`
        # and `${GIT:-git}` all run git, and none reads as git in the words (#189)
        if _built_at_run_time(command_parts[start].plain()):
            return (
                "Refused: the command's name is built while it runs, so it can't be"
                " checked. Write git directly"
            )
        if _mentions_git([word.plain() for word in command_parts]):
            return (
                "Refused: start each git command with git, not through another command"
                " or path"
            )
    return None


def _built_at_run_time(name: str) -> bool:
    return "$" in name or "`" in name


def unquote(value: str) -> str:
    """Takes off the quotes a model can put around the whole command."""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value
