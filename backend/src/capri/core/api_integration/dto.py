from dataclasses import dataclass, field
from typing import Literal

AuthMethod = Literal["bearer_token"]


@dataclass(frozen=True)
class NewApiIntegration:
    name: str
    description: str
    auth_method: AuthMethod
    base_url: str
    secret: str = field(repr=False)


@dataclass(frozen=True)
class ApiIntegration:
    """With its secret, for the agent's tools."""

    name: str
    description: str
    auth_method: AuthMethod
    base_url: str
    secret: str = field(repr=False)
