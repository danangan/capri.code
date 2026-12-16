from dataclasses import asdict, dataclass, field
from enum import StrEnum

DEFAULT_TIMEOUT_MINUTES = 15
MAX_TIMEOUT_MINUTES = 12 * 60


class RunStatus(StrEnum):
    PENDING = "pending"
    INTERRUPTED = "interrupted"
    """The worker stopped during it. It continues when the worker starts again."""
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    CANCELLING = "cancelling"
    """The user asked to cancel it, and the worker hasn't stopped it yet."""
    CANCELLED = "cancelled"


UNFINISHED = (RunStatus.RUNNING, RunStatus.CANCELLING, RunStatus.INTERRUPTED)
"""Unfinished runs, which continue when the worker starts again."""


class TaskStatus(StrEnum):
    """The latest run's status, unless the task is waiting for a run or was cancelled
    before its first one."""

    SCHEDULED = "scheduled"
    """Waiting for its first scheduled run."""
    PENDING = "pending"
    """In the queue, including for a retry."""
    RUNNING = RunStatus.RUNNING
    SUCCESS = RunStatus.SUCCESS
    FAILED = RunStatus.FAILED
    CANCELLING = RunStatus.CANCELLING
    CANCELLED = RunStatus.CANCELLED
    INTERRUPTED = RunStatus.INTERRUPTED


@dataclass(frozen=True)
class TaskDTO:
    """A task. The user sets the fields up to `disabled`; `pinned` has its own action.
    The app sets the rest, which are None in a new task or a change."""

    instruction: str
    title: str | None = None
    repos: list[str] = field(default_factory=list)
    system_prompt: str | None = None
    """None for the default, which is to open a pull request."""
    model: str | None = None
    timeout_minutes: int = DEFAULT_TIMEOUT_MINUTES
    schedule: str | None = None
    """Cron, or None for a one-time task."""
    timezone: str | None = None
    """None for a one-time task. A schedule without one is in UTC."""
    disabled: bool | None = None
    """Only for a scheduled task. A change keeps it as it is when None, and a new task
    is enabled."""
    pinned: bool | None = None
    pinned_at: str | None = None
    id: str | None = None
    status: TaskStatus | None = None
    next_run_at: str | None = None
    """None for a one-time or disabled task."""
    created_at: str | None = None
    updated_at: str | None = None
    repo: str | None = None
    last_run_at: str | None = None
    """When its latest run started. Only lists have it."""

    def to_json(self) -> dict:
        """As backend-go's API returns it, without last_run_at outside of lists."""
        body = asdict(self)
        if body["last_run_at"] is None:
            del body["last_run_at"]
        return body


@dataclass(frozen=True)
class RunDTO:
    """What the agent needs to do a run."""

    id: str
    task_id: str
    instruction: str
    repo: str | None
    repos: list[str]
    model: str | None
    system_prompt: str | None
    timeout_minutes: int
    history: list[dict] | None = None
    """The agent's messages when it was interrupted, to continue from."""


@dataclass(frozen=True)
class RunResult:
    title: str
    value: str


@dataclass
class RunSummary:
    """A run in a task's list, with what its result reports."""

    id: str
    model: str | None
    status: RunStatus
    result: str | None
    started_at: str
    finished_at: str | None
    input_tokens: int = 0
    output_tokens: int = 0
    context_tokens: int = 0
    context_window: int = 0
    """The run's model's, which isn't stored."""
    pr_url: str | None = None
    results: list[RunResult] = field(default_factory=list)

    def to_json(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class TaskRef:
    """The task a run belongs to, as the run's page shows it."""

    id: str
    title: str | None
    instruction: str


@dataclass
class RunDetail(RunSummary):
    """A run with the task it belongs to. The run's page is reached by the run's id
    alone."""

    task: TaskRef | None = None


@dataclass(frozen=True)
class TokenTotals:
    input_tokens: int = 0
    output_tokens: int = 0
