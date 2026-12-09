"""Splits a shell command the model sent to run_github_command into its commands."""

import shlex
from collections.abc import Callable, Collection, Iterator

# Shell operators that separate commands. They must stay unquoted so chaining works.
OPERATORS = {"&&", "||", ";;", ";", "|", "&", "(", ")"}

# Global git options that take a value as the next argument
_GIT_VALUE_OPTIONS = {
    "-c",
    "-C",
    "--git-dir",
    "--work-tree",
    "--namespace",
    "--super-prefix",
    "--config-env",
}
_PUSH_VALUE_OPTIONS = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}
# Config that can make a push do something its arguments don't show
_RISKY_CONFIG = ("alias.", "remote.", "push.")
_FORCE = {"--force", "--force-with-lease"}
_DELETE = {"--delete", "--mirror", "--prune", "--all", "--branches"}


def tokenize(command: str) -> list[str]:
    lex = shlex.shlex(command, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    return list(lex)


def segments(tokens: list[str]) -> Iterator[list[str]]:
    segment: list[str] = []
    for token in tokens:
        if token in OPERATORS:
            if segment:
                yield segment
            segment = []
        else:
            segment.append(token)
    if segment:
        yield segment


def _split_git(args: list[str]) -> tuple[list[str], list[str]]:
    """Returns the config keys set with -c or --config-env, and the subcommand with its
    arguments."""
    config: list[str] = []
    i = 1
    while i < len(args) and args[i].startswith("-"):
        option, attached, value = args[i].partition("=")
        if option in _GIT_VALUE_OPTIONS and not attached:
            value = args[i + 1] if i + 1 < len(args) else ""
            i += 1
        if option in ("-c", "--config-env"):
            config.append(value.split("=", 1)[0].lower())
        i += 1
    return config, args[i:]


def _push_problem(
    args: list[str], protected: Callable[[], Collection[str]]
) -> str | None:
    positional: list[str] = []
    i = 0
    while i < len(args):
        arg = args[i]
        option = arg.split("=", 1)[0]
        if arg == "--":
            positional.extend(args[i + 1 :])
            break
        if option in _FORCE:
            return "force-pushing"
        if option in _DELETE:
            return f"`git push {option}`, which can delete or overwrite remote branches"
        if option in _PUSH_VALUE_OPTIONS and "=" not in arg:
            i += 1
        elif arg.startswith("-") and not arg.startswith("--"):
            flags = arg[1:].split("o", 1)[0]
            if "f" in flags:
                return "force-pushing"
            if "d" in flags:
                return "deleting remote branches or tags"
            if arg.endswith("o") and flags == arg[1:-1]:
                # -o's value is the next argument
                i += 1
        elif not arg.startswith("-"):
            positional.append(arg)
        i += 1

    refspecs = positional[1:]
    if not refspecs:
        return "a push without a branch, since it could go to the base branch"
    for refspec in refspecs:
        if refspec.startswith("+"):
            return "force-pushing"
        source, colon, destination = refspec.partition(":")
        if colon and not source:
            return "deleting remote branches or tags"
        destination = destination if colon else source
        destination = destination.removeprefix("refs/heads/")
        if destination in ("HEAD", "@"):
            return "a push to HEAD, since it could go to the base branch"
        if destination in protected():
            return f"a push to {destination}, the base or default branch"
    return None


def refused_push(command: str, protected: Callable[[], Collection[str]]) -> str | None:
    """Returns why the command is refused, if any of its git commands force-pushes, deletes
    remote refs, or pushes to a protected branch. `protected` is only called for pushes."""
    for args in segments(tokenize(command)):
        if args[0] != "git":
            continue
        config, rest = _split_git(args)
        if rest[:1] == ["config"]:
            # Pushes must name a branch, so of saved config only aliases can change one
            config += [a.lower() for a in rest[1:] if a.lower().startswith("alias.")]
            rest = []
        risky = [key for key in config if key.startswith(_RISKY_CONFIG)]
        if risky:
            problem = f"setting {risky[0]}"
        elif rest[:1] == ["push"]:
            problem = _push_problem(rest[1:], protected)
        else:
            continue
        if problem:
            return (
                f"Refused: {problem} isn't allowed. Push your work to a new branch, "
                "such as `git push origin HEAD:agent/<short-name>`."
            )
    return None


__all__ = ["OPERATORS", "refused_push", "segments", "tokenize"]
