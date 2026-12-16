from dataclasses import asdict, dataclass, field

DAYS_7 = 7
DAYS_14 = 14
DAYS_30 = 30
"""The ranges the Usage page offers. Automated summaries use the month."""
MAX_DAYS = DAYS_30


@dataclass
class DayUsage:
    """A day's tokens, from its runs and from its chats."""

    date: str
    """The day in UTC, as YYYY-MM-DD."""
    input_tokens: int = 0
    output_tokens: int = 0
    task_tokens: int = 0
    chat_tokens: int = 0
    task_input_tokens: int = 0
    task_output_tokens: int = 0
    chat_input_tokens: int = 0
    chat_output_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        """What the bar chart and the total count."""
        return self.input_tokens + self.output_tokens


@dataclass
class Usage:
    """The range's days, oldest first, including the empty ones. total_tokens is every
    token used so far, whatever the range."""

    days: list[DayUsage] = field(default_factory=list)
    total_tokens: int = 0

    def to_json(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, body: dict) -> Usage:
        return cls(
            days=[DayUsage(**day) for day in body["days"]],
            total_tokens=body["total_tokens"],
        )
