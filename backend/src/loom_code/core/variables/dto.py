from dataclasses import dataclass, field


@dataclass(frozen=True)
class Variable:
    value: str = field(repr=False)
    secret: bool
