"""Best-effort removal of secrets from text. Can't find encoded or unlabelled ones."""

import re
from typing import Any

PLACEHOLDER = "[REDACTED_SECRET]"


def _assignments(name: str, value: str) -> list[re.Pattern[str]]:
    """Patterns for quoted and unquoted values. `name` includes the operator."""
    return [
        re.compile(
            # The quotes can be escaped, for JSON inside a string
            rf"{name}(?P<quote>\\?[\"'])"
            rf"(?P<secret>{value}(?:(?!(?P=quote))(?:\\.|[^\n\\])){{4,}})"
        ),
        re.compile(rf"{name}(?P<secret>{value}[^\s\"'\\,;]{{4,}})"),
    ]


# Only the `secret` group is replaced, or the whole match if there isn't one. The
# lookbehinds and length limits also keep large outputs fast.
_SECRETS = [
    re.compile(
        r"-----BEGIN [A-Z0-9 ]{0,30}PRIVATE KEY(?: BLOCK)?-----"
        r"(?:.{0,10000}?-----END [A-Z0-9 ]{0,30}PRIVATE KEY(?: BLOCK)?-----"
        # Cut off, e.g. by head
        r"|(?:\\[nr]|[A-Za-z0-9+/=\s]){40,})",
        re.DOTALL,
    ),
    re.compile(
        r"(?<![A-Za-z0-9])(?:"
        r"gh[pousr]_[\w.-]{20,}|github_pat_\w{20,}|glpat-[\w-]{20,}"  # GitHub, GitLab
        r"|hf_[A-Za-z0-9]{30,}|rpa_[A-Za-z0-9]{30,}"  # Hugging Face, RunPod
        r"|(?:AKIA|ASIA)[A-Z0-9]{16}|AIza[\w-]{35}"  # AWS, Google
        r"|xox[a-z]-[\w-]{10,}|[rs]k_live_\w{16,}"  # Slack, Stripe
        r"|npm_[A-Za-z0-9]{36}|pypi-[\w-]{50,}"
        r")"
    ),
    # OpenAI and Anthropic. Needs a digit, unlike CSS classes such as sk-loading-...
    re.compile(r"(?<![\w-])sk-(?=[\w-]{0,200}\d)[\w-]{20,}"),
    # JWT
    re.compile(r"(?<![\w-])eyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]+"),
    re.compile(
        r"(?i)\bauthorization\\?[\"']?\s{0,5}[:=]\s{0,5}\\?[\"']?"
        r"(?:basic|bearer|token)\s{1,5}(?P<secret>[\w+/=.~-]{8,})"
    ),
    # Password in a URL, unless it's a variable
    re.compile(r"://[^\s/:@\"']{0,200}:(?P<secret>(?![${<%\[])[^\s/@\"']{1,500})@"),
    # As in .env files. Not variables or code, such as API_KEY=os.environ["API_KEY"].
    *_assignments(
        r"(?<![A-Za-z0-9_$])[A-Z0-9_]{0,60}(?:PASSWORD|PASSWD|PASSPHRASE|SECRET"
        r"|SECRET_KEY_BASE|TOKEN|API_?KEY|(?:SECRET|ACCESS|PRIVATE|ENCRYPTION)_KEY)=",
        r"(?![=${<`]|\[REDACTED|[A-Za-z_][\w.]{0,100}[(\[])",
    ),
]

# Also matches harmless code, such as `password: string`
_LIKELY_SECRETS = _assignments(
    r"(?i:(?<![\w-])[\w-]{0,60}(?:passwo?r?d|passphrase|secret|token(?!s)|api[_-]?key"
    r"|(?:secret|access|private|encryption)[_-]?key|credential)[\w-]{0,20}"
    r"\\?[\"']?\s{0,5}[:=]\s{0,5})",
    r"(?!\[REDACTED)",
)
_SECRET_NAME = re.compile(
    r"(?i)passwo?r?d|passphrase|secret|token(?!s)|credential|authorization"
    r"|(?:api|secret|access|private|encryption)[_-]?key"
)


def _replace(match: re.Match[str]) -> str:
    if "secret" not in match.re.groupindex:
        return PLACEHOLDER
    start = match.start("secret") - match.start()
    end = match.end("secret") - match.start()
    return match[0][:start] + PLACEHOLDER + match[0][end:]


def _redact(text: str, patterns: list[re.Pattern[str]]) -> str:
    for pattern in patterns:
        text = pattern.sub(_replace, text)
    return text


def redact(text: str) -> str:
    """For text the agent uses, so it only removes what's very likely a secret."""
    return _redact(text, _SECRETS)


def redact_values(text: str, values: list[str]) -> str:
    """Replaces these exact values, such as the secrets saved in Settings. redact only
    knows well-known formats, so a value it doesn't recognize, such as a password,
    would otherwise reach the model."""
    for value in values:
        text = text.replace(value, PLACEHOLDER)
    return text


def redact_log(value: Any) -> Any:
    """For text or JSON that's only read by people, so it removes more."""
    if isinstance(value, str):
        return _redact(redact(value), _LIKELY_SECRETS)
    if isinstance(value, list):
        return [redact_log(item) for item in value]
    if isinstance(value, dict):
        return {
            key: PLACEHOLDER
            if isinstance(item, str) and item and _SECRET_NAME.search(key)
            else redact_log(item)
            for key, item in value.items()
        }
    return value
