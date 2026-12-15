"""Reads shell commands as a POSIX shell does, as far as the git tools need: words with
their quotes removed, operators, heredoc bodies and command substitutions. Ported from
backend-go's git/shell.go."""

import re
from dataclasses import dataclass, field

OPERATORS = (
    # Longer ones first, so that >> isn't read as two >
    "&>>",
    "<<-",
    "<<<",
    "&&",
    "||",
    ";;",
    "|&",
    ">>",
    ">&",
    "<&",
    "&>",
    ">|",
    "<<",
    ";",
    "|",
    "&",
    "(",
    ")",
    ">",
    "<",
)
REDIRECTS = {">", ">>", ">|", "&>", "&>>", "<", "<<", "<<-", "<<<", ">&", "<&"}
"""Operators followed by a word the shell reads as a file or data, not a command."""
KEYWORDS = {
    "do",
    "then",
    "else",
    "elif",
    "if",
    "while",
    "until",
    "fi",
    "done",
    "esac",
    "!",
    "time",
    "{",
    "}",
}
"""Reserved words that can come before a command, such as the do in
`for f in *.go; do git add "$f"; done`."""
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
"""The NAME=value words a shell reads before it runs the command."""

_SPACE = " \t\r"
_OPERATOR_CHARS = "&|;()<>"


@dataclass
class Word:
    """One word or operator of a shell command, with the text it was written as."""

    text: str
    """As written, quotes and expansions included."""
    value: str = ""
    """After quote removal, which is what the shell passes on."""
    before: str = ""
    """The whitespace before it, as written."""
    operator: bool = False
    """An operator such as && or >, which ends a command."""
    raw: bool = False
    """Text the shell reads as data, such as a heredoc's body."""
    substs: list[tuple[int, int]] = field(default_factory=list)
    """The commands inside its $(...) or `...`, as (start, end) of text."""

    def plain(self) -> str:
        """The text with the commands of its substitutions left out, so a word that only
        mentions git inside $(...) differs from one that names it itself."""
        text = self.text
        for start, end in reversed(self.substs):
            text = text[:start] + " " + text[end:]
        return text


def words(command: str) -> list[Word]:
    """Splits a command into its words and operators, keeping each word's text and the
    whitespace before it, so the command can be written back as it was."""
    out: list[Word] = []
    heredocs: list[str] = []
    before = ""
    delimiter = False
    i = 0
    while i < len(command):
        char = command[i]
        if char == "\n":
            out.append(Word("\n", before=before, operator=True))
            before = ""
            i += 1
            # A heredoc's body is data, so it stays as one piece
            for heredoc in heredocs:
                body, i = _heredoc_body(command, i, heredoc)
                out.append(Word(body, raw=True))
            heredocs, delimiter = [], False
        elif char in _SPACE:
            start = i
            while i < len(command) and command[i] in _SPACE:
                i += 1
            before += command[start:i]
        elif char in _OPERATOR_CHARS:
            operator = _operator_at(command, i)
            out.append(Word(operator, operator, before, operator=True))
            before = ""
            i += len(operator)
            delimiter = operator in ("<<", "<<-")
        else:
            word, i = _scan_word(command, i)
            word.before = before
            before = ""
            if delimiter:
                heredocs.append(word.value)
                delimiter = False
            out.append(word)
    return out


def join_words(parts: list[Word]) -> str:
    """The command the words were read from, with any changes made to their text."""
    return "".join(word.before + word.text for word in parts)


def command_words(parts: list[Word]) -> list[list[int]]:
    """Each command's word indices, with redirections left out. A command's first words
    may be assignments or keywords, which words_command_start steps over. The commands
    inside a $(...) substitution aren't included: their text is separate."""
    out: list[list[int]] = []
    command: list[int] = []
    redirect = False
    for i, word in enumerate(parts):
        if word.operator or word.raw:
            # A number written straight against a redirection names the file
            # descriptor, as in 2>&1, so it isn't an argument. With a space, as in
            # -n 2 > out, it is.
            if (
                word.operator
                and word.text in REDIRECTS
                and word.before == ""
                and command
                and parts[command[-1]].value.isdigit()
                and parts[command[-1]].value.isascii()
            ):
                command.pop()
            if command:
                out.append(command)
                command = []
            redirect = word.operator and word.text in REDIRECTS
            continue
        if redirect:
            redirect = False
            continue
        command.append(i)
    if command:
        out.append(command)
    return out


def commands(parts: list[Word]) -> list[list[Word]]:
    """Each command's words in order, with redirections left out, including the
    commands inside command substitutions such as $(git log)."""
    out: list[list[Word]] = []
    for indices in command_words(parts):
        out.append([parts[i] for i in indices])
        for i in indices:
            for start, end in parts[i].substs:
                out.extend(commands(words(parts[i].text[start:end])))
    return out


def words_command_start(parts: list[Word]) -> int:
    """The index of the command's own name: the first word that isn't an assignment
    or a keyword such as do."""
    for i, word in enumerate(parts):
        if not (ASSIGNMENT.match(word.text) or word.value in KEYWORDS):
            return i
    return len(parts)


def values(parts: list[Word]) -> list[str]:
    """What the shell passes to the command."""
    return [word.value for word in parts]


def _scan_word(command: str, start: int) -> tuple[Word, int]:
    text: list[str] = []
    value: list[str] = []
    substs: list[tuple[int, int]] = []
    quote = ""
    i = start
    while i < len(command):
        char = command[i]
        if not quote and _ends_word(char):
            break
        if quote == "'":
            text.append(char)
            if char == "'":
                quote = ""
            else:
                value.append(char)
            i += 1
        elif char == "'" and not quote:
            quote = "'"
            text.append(char)
            i += 1
        elif char == '"':
            quote = "" if quote == '"' else '"'
            text.append(char)
            i += 1
        elif char == "\\" and i + 1 < len(command):
            following = command[i + 1]
            text.append(char + following)
            # Inside double quotes, a backslash only quotes " \ $ and `
            if quote == '"' and following not in '"\\$`':
                value.append(char)
            value.append(following)
            i += 2
        elif command.startswith("$(", i) and not command.startswith("$((", i):
            inner, end = _substitution(command, i + 1)
            at = len("".join(text))
            text.append(f"$({inner})")
            value.append(f"$({inner})")
            substs.append((at + 2, at + 2 + len(inner)))
            i = end + 1
        elif char == "`":
            inner, end = _backticks(command, i)
            at = len("".join(text))
            text.append(f"`{inner}`")
            value.append(f"`{inner}`")
            substs.append((at + 1, at + 1 + len(inner)))
            i = end + 1
        elif command.startswith("$'", i):
            # ANSI-C quoting decodes its escapes before the shell runs the word, so
            # $'\147it' is the name it spells
            quoted, end = _ansi_c(command, i + 2)
            text.append(command[i:end])
            value.append(quoted)
            i = end
        elif command.startswith("${", i):
            end = _brace(command, i + 1)
            text.append(command[i:end])
            value.append(command[i:end])
            i = end
        else:
            text.append(char)
            value.append(char)
            i += 1
    return Word("".join(text), "".join(value), substs=substs), i


def _ansi_c(command: str, start: int) -> tuple[str, int]:
    """Decodes the $'...' whose text starts at start. Returns it and the index after
    the closing quote."""
    out: list[str] = []
    i = start
    while i < len(command):
        char = command[i]
        if char == "'":
            return "".join(out), i + 1
        if char == "\\":
            if i + 1 >= len(command):
                return "".join(out), i + 1
            decoded, width = _ansi_c_escape(command[i + 1 :])
            out.append(decoded)
            i += width
        else:
            out.append(char)
        i += 1
    return "".join(out), len(command)


_SIMPLE_ESCAPES = {
    "a": "\a",
    "b": "\b",
    "e": "\x1b",
    "E": "\x1b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "v": "\v",
}


def _ansi_c_escape(rest: str) -> tuple[str, int]:
    """The escape that follows a backslash inside $'...', and its width."""
    if "0" <= rest[0] <= "7":
        number = 0
        width = 0
        while width < 3 and width < len(rest) and "0" <= rest[width] <= "7":
            number = number * 8 + int(rest[width])
            width += 1
        return chr(number), width
    digits = {"x": 2, "u": 4, "U": 8}.get(rest[0], 0)
    if digits:
        number, read = 0, 1
        while read <= digits and read < len(rest):
            digit = "0123456789abcdef".find(rest[read].lower())
            if digit < 0:
                break
            number = number * 16 + digit
            read += 1
        if read == 1:
            return rest[:1], 1
        return chr(min(number, 0x10FFFF)), read
    return _SIMPLE_ESCAPES.get(rest[0], rest[:1]), 1


def _substitution(command: str, open_at: int) -> tuple[str, int]:
    """The command inside the $( whose ( is at open_at, and its closing )'s index."""
    depth = 0
    i = open_at
    while i < len(command):
        char = command[i]
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return command[open_at + 1 : i], i
        elif char == "\\":
            i += 1
        elif char in "'\"":
            i = _closing_quote(command, i)
        i += 1
    return command[open_at + 1 :], len(command)


def _backticks(command: str, open_at: int) -> tuple[str, int]:
    i = open_at + 1
    while i < len(command):
        if command[i] == "\\":
            i += 1
        elif command[i] == "`":
            return command[open_at + 1 : i], i
        i += 1
    return command[open_at + 1 :], len(command)


def _brace(command: str, open_at: int) -> int:
    """The index after the } that closes the ${ at open_at."""
    depth = 0
    i = open_at
    while i < len(command):
        char = command[i]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        elif char == "\\":
            i += 1
        i += 1
    return len(command)


def _closing_quote(command: str, open_at: int) -> int:
    quote = command[open_at]
    i = open_at + 1
    while i < len(command):
        if command[i] == "\\" and quote == '"':
            i += 2
            continue
        if command[i] == quote:
            return i
        i += 1
    return len(command) - 1


def _heredoc_body(command: str, start: int, delimiter: str) -> tuple[str, int]:
    """The body from start, up to and including the line that's just its delimiter,
    and the index after it."""
    i = start
    while i < len(command):
        end = command.find("\n", i)
        if end < 0:
            return command[start:], len(command)
        line = command[i:end]
        i = end + 1
        if line.strip() == delimiter:
            return command[start:i], i
    return command[start:], len(command)


def _operator_at(command: str, start: int) -> str:
    return next((op for op in OPERATORS if command.startswith(op, start)), "")


def _ends_word(char: str) -> bool:
    return char in _SPACE or char == "\n" or char in _OPERATOR_CHARS
