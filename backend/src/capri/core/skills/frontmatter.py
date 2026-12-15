def parse_front_matter(text: str) -> tuple[dict[str, str], str] | None:
    """The top-level `key: value` pairs between the leading `---` lines, and the rest.
    Handles quoted values and `|` or `>` blocks, which is all a SKILL.md's name and
    description use. None if the file has no front matter."""
    lines = text.removeprefix("﻿").replace("\r\n", "\n").split("\n")
    if lines[0].strip() != "---":
        return None
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        return None
    fields: dict[str, str] = {}
    i = 1
    while i < end:
        line = lines[i]
        i += 1
        if not line or line[0] in " \t#" or ":" not in line:
            continue
        key, value = (part.strip() for part in line.split(":", 1))
        if value.startswith(("|", ">")):
            block = []
            while i < end and (not lines[i] or lines[i][0] in " \t"):
                block.append(lines[i].strip())
                i += 1
            separator = "\n" if value[0] == "|" else " "
            fields[key] = separator.join(block).strip()
            continue
        fields[key] = _unquote(value)
    return fields, "\n".join(lines[end + 1 :])


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return value[1:-1].replace('\\"', '"')
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1].replace("''", "'")
    return value
