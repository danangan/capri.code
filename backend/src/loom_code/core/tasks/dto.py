from dataclasses import dataclass, field
from enum import StrEnum

DEFAULT_TIMEOUT_MINUTES = 15
MAX_TIMEOUT_MINUTES = 12 * 60


@dataclass(frozen=True)
class TaskFields:
    """What a user sets on a task. The API validates them."""

    instruction: str
    title: str | None = None
    repos: list[str] = field(default_factory=list)
    system_prompt: str | None = None
    """None for the default, which is to open a pull request."""
    model: str | None = None
    timeout_minutes: int = DEFAULT_TIMEOUT_MINUTES
    schedule: str | None = None
    """Cron, or None for a one-time task."""
    timezone: str = "UTC"
    disabled: bool | None = None
    """Only for a scheduled task. None keeps it as it is, which is enabled for a new
    task."""


class RunStatus(StrEnum):
    PENDING = "pending"
    """Waiting to be picked up by the worker"""
    RUNNING = "running"
    """Currently being worked on"""
    SUCCESS = "success"
    """Has been ran successfully"""
    FAILED = "failed"
    """Run failed, can be because of executin error or just for other failure"""
    CANCELLING = "cancelling"
    """User has requested to cancel the run"""
    CANCELLED = "cancelled"
    """Run has been successfully cancelled"""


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


@dataclass(frozen=True)
class RunInput:
    """What the agent needs to do a run."""

    id: str
    task_id: str
    instruction: str
    repo: str | None
    repos: list[str]
    model: str | None
    system_prompt: str | None
    timeout_minutes: int
