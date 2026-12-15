"""Checks the git commands of a shell command the model sent to run_github_command.
Ported from backend-go's git/command.go."""

from collections.abc import Callable, Collection

from .shell import ASSIGNMENT, KEYWORDS, REDIRECTS, words

OPERATORS = {
    "&&",
    "||",
    ";;",
    "|&",
    ";",
    "|",
    "&",
    "(",
    ")",
    "\n",
    ">",
    ">>",
    ">|",
    "&>",
    "&>>",
    "<",
    "<<",
    "<<-",
    "<<<",
    ">&",
    "<&",
}
"""Separate commands or redirect output, and the newline ends a command. They must stay
unquoted so chaining and redirections work."""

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
    """Words and operators after quote removal. A newline is kept as the operator it
    is, so the next line is read as its own command, and a heredoc's body is left
    out, since it's data."""
    tokens = []
    for word in words(command):
        if word.raw:
            continue
        # A newline is an operator whose value is empty, so its text is kept
        tokens.append(word.text if word.operator else word.value)
    return tokens


def segments(tokens: list[str]) -> list[list[str]]:
    """Each command's words, with a redirection's file name left out so it isn't read
    as an argument."""
    out: list[list[str]] = []
    segment: list[str] = []
    redirect = False
    for token in tokens:
        if token in OPERATORS:
            if segment:
                out.append(segment)
            segment = []
            redirect = token in REDIRECTS
            continue
        if redirect:
            redirect = False
            continue
        segment.append(token)
    if segment:
        out.append(segment)
    return out


def command_start(segment: list[str]) -> int:
    """The index of the command's name, after the NAME=value assignments and keywords
    a shell reads first, such as the then in `if true; then git push ...; fi`."""
    for i, token in enumerate(segment):
        if not ASSIGNMENT.match(token) and token not in KEYWORDS:
            return i
    return len(segment)


def _split_git(args: list[str]) -> tuple[list[str], list[str]]:
    """The config keys set with -c or --config-env, and the subcommand with its
    arguments."""
    config: list[str] = []
    i = 1
    while i < len(args) and args[i].startswith("-"):
        option, _, value = args[i].partition("=")
        if option in _GIT_VALUE_OPTIONS and not value:
            value = args[i + 1] if i + 1 < len(args) else ""
            i += 1
        if option in ("-c", "--config-env"):
            config.append(value.split("=", 1)[0].lower())
        i += 1
    return config, args[i:]


def _dynamic(text: str) -> bool:
    """Command, parameter, or variable expansion can build a ref while it runs, so the
    branch a push goes to can't be checked."""
    return "`" in text or "$" in text


def _push_problem(args: list[str], protected: Collection[str]) -> str | None:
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
            flags = arg[1:]
            if "f" in flags:
                return "force-pushing"
            if "d" in flags:
                return "deleting remote branches or tags"
            if flags.endswith("o"):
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
        if not colon:
            destination = source
        if _dynamic(refspec) or _dynamic(destination) or (colon and _dynamic(source)):
            return (
                "a push with a dynamically constructed refspec, since the target branch"
                " can't be verified"
            )
        destination = destination.removeprefix("refs/heads/")
        if destination in ("HEAD", "@"):
            return "a push to HEAD, since it could go to the base branch"
        if destination in protected:
            return f"a push to {destination}, the base or default branch"
    return None


def refused_push(command: str, protected: Callable[[], Collection[str]]) -> str | None:
    """Why the command is refused, if any of its git commands force-pushes, deletes
    remote refs, or pushes to a protected branch. `protected` is only called for
    pushes, and may raise."""
    for segment in segments(tokenize(command)):
        # `CI=1 git push ...` and `if true; then git push ...; fi` run git just as
        # `git push ...` does
        args = segment[command_start(segment) :]
        if not args or args[0] != "git":
            continue
        config, rest = _split_git(args)
        if not rest:
            continue
        # A subcommand built while it runs might be push, so it's refused (#219)
        if "$" in rest[0] or "`" in rest[0]:
            return (
                "Refused: the git subcommand is built while it runs, so it can't be"
                " checked safely. Write the git subcommand directly."
            )
        if rest[0] == "config":
            # Pushes must name a branch, so of saved config only aliases can change one
            config += [a.lower() for a in rest[1:] if a.lower().startswith("alias.")]
            rest = []
        risky = next((key for key in config if key.startswith(_RISKY_CONFIG)), None)
        if risky:
            problem = f"setting {risky}"
        elif rest[:1] == ["push"]:
            problem = _push_problem(rest[1:], protected())
        else:
            continue
        if problem:
            return (
                f"Refused: {problem} isn't allowed. Push your work to a new branch, "
                "such as `git push origin HEAD:capri/<short-name>`."
            )
    return None


def with_identity(name: str, email: str, args: list[str]) -> list[str]:
    """Runs a `git ...` argv under env with the author and committer set. Git's
    GIT_AUTHOR_* and GIT_COMMITTER_* variables beat user.name and user.email from any
    config or -c option, so the command can't commit as anyone else."""
    return [
        "env",
        f"GIT_AUTHOR_NAME={name}",
        f"GIT_AUTHOR_EMAIL={email}",
        f"GIT_COMMITTER_NAME={name}",
        f"GIT_COMMITTER_EMAIL={email}",
        *args,
    ]
