"""The secrets the agent's sandbox gets as environment variables."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class NewAgentSecret:
    name: str
    description: str
    value: str = field(repr=False)
    """What the sandbox's environment gets."""


@dataclass(frozen=True)
class AgentSecretUpdate:
    name: str
    description: str
    value: str | None = field(default=None, repr=False)
    """None keeps the saved value, since the API never returns it."""


@dataclass(frozen=True)
class SecretEnv:
    """A secret as the sandbox's environment gets it."""

    name: str
    value: str = field(repr=False)
