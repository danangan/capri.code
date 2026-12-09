from dataclasses import dataclass, field
from enum import StrEnum

DEFAULT_TIMEOUT_MINUTES = 15
MAX_TIMEOUT_MINUTES = 12 * 60


class RunStatus(StrEnum):
    PENDING = "pending"
    """Waiting to be picked up by the worker"""
    INTERRUPTED = "interrupted"
    """The worker stopped during it. It continues when the worker starts again."""
    RUNNING = "running"
    """Currently being worked on"""
    SUCCESS = "success"
    """Has been ran successfully"""
    FAILED = "failed"
    """Run failed, can be because of executin error or just for other failure"""
    CANCELLING = "cancelling"
    """Intentional cancellation request"""
    CANCELLED = "cancelled"
    """"""


UNFINISHED = (RunStatus.RUNNING, RunStatus.CANCELLING, RunStatus.INTERRUPTED)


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
    """A task. The user sets the fields up to `disabled`, which the API validates. The
    app sets the rest, which are None in a new task or a change."""

    instruction: str
    title: str | None = None
    repos: list[str] = field(default_factory=list)
    system_prompt: str | None = None
    """None for the default, which is to open a pull request."""
    model: str | None = None
    timeout_minutes: int = DEFAULT_TIMEOUT_MINUTES
    schedule: str | None = None
    """Cron, or None for a one-time task."""
    timezone: str | None = "UTC"
    """None for a stored one-time task."""
    disabled: bool | None = None
    """Only for a scheduled task. A change keeps it as it is when None, and a new
    task is enabled."""
    id: str | None = None
    status: TaskStatus | None = None
    next_run_at: str | None = None
    """None for a one-time or disabled task."""
    created_at: str | None = None
    updated_at: str | None = None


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
