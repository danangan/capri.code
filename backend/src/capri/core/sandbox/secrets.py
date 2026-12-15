"""Hands secrets to a sandbox command through its stdin, never its command line."""

import re
from collections.abc import Sequence

from ..agent_secret.dto import SecretEnv

SHELL_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")


def leaked_secret_in_command(command: str, secrets: Sequence[SecretEnv]) -> str:
    """The name of the secret whose value is in the command, since host argv is
    visible to other processes."""
    for secret in secrets:
        if secret.value and secret.value in command:
            return secret.name
    return ""


def refusal(name: str) -> str:
    return (
        f"refused: command contains a secret value ({name});"
        " pass secrets via sandbox environment instead"
    )


def with_secrets(secrets: Sequence[SecretEnv], command: str) -> str:
    """Reads the secrets from stdin, which only this command's shell sees.

    backend-go unsets them before the command, which then never gets them. Here they're
    set for the command, so something it leaves running in the background keeps them.
    """
    if not secrets:
        return command
    # Not &&, so a line that fails, such as a name the shell refuses, doesn't stop the
    # command from running
    return f'eval "$(cat)"; {command}'


def prelude(secrets: Sequence[SecretEnv]) -> str:
    """The shell that sets the secrets, without any output. A name a shell can't set is
    skipped, though callers already filter them, so no broken export line is emitted."""
    return "".join(
        f"export {secret.name}={quote_for_shell(secret.value)}\n"
        for secret in secrets
        if SHELL_NAME.fullmatch(secret.name)
    )


def secret_values(secrets: Sequence[SecretEnv]) -> list[str]:
    return [secret.value for secret in secrets if secret.value]


def quote_for_shell(value: str) -> str:
    return "'" + value.replace("'", "'\\''") + "'"
