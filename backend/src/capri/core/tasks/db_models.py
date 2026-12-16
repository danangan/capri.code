from sqlalchemy import ColumnElement, case, func, select
from sqlalchemy.orm import Mapped, column_property, mapped_column

from ..db.orm import Base, JSONText, now, rowid, to_text
from .dto import UNFINISHED, TaskStatus
from .schedule import next_run, normalize_timezone


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(primary_key=True)
    task_id: Mapped[str]
    status: Mapped[str]
    result: Mapped[str | None]
    started_at: Mapped[str]
    finished_at: Mapped[str | None]
    history: Mapped[list[dict] | None] = mapped_column(JSONText)
    """The agent's messages, so an interrupted run can continue. None once it ends."""
    interruptions: Mapped[int] = mapped_column(server_default="0")
    input_tokens: Mapped[int] = mapped_column(server_default="0")
    output_tokens: Mapped[int] = mapped_column(server_default="0")
    context_tokens: Mapped[int] = mapped_column(server_default="0")
    model: Mapped[str | None]
    """The model it started with, even if its task's model changes later."""


class Task(Base):
    """A task has runs, and a run has logs."""

    __tablename__ = "tasks"

    id: Mapped[str] = mapped_column(primary_key=True)
    title: Mapped[str | None]
    instruction: Mapped[str]
    system_prompt: Mapped[str | None]
    """None for the default."""
    repo: Mapped[str | None]
    repos: Mapped[list[str]] = mapped_column(JSONText, server_default="[]")
    base_branch: Mapped[str | None]
    """Unused: the agent works from each repository's default branch."""
    model: Mapped[str | None]
    timeout_minutes: Mapped[int] = mapped_column(server_default="15")
    queued: Mapped[bool] = mapped_column()
    schedule: Mapped[str | None] = mapped_column()
    """Cron, or None for a one-time task."""
    timezone: Mapped[str | None]
    next_run_at: Mapped[str | None]
    """None for a one-time or disabled task."""
    disabled: Mapped[bool] = mapped_column(server_default="0")
    """Only a scheduled task can be. The worker doesn't start its runs."""
    pinned: Mapped[bool] = mapped_column(server_default="0")
    pinned_at: Mapped[str | None]
    created_at: Mapped[str]
    updated_at: Mapped[str]

    # Not stored, so it can't differ from its latest run's
    status: Mapped[str] = column_property(
        case(
            (queued, TaskStatus.PENDING.value),
            else_=func.coalesce(
                select(Run.status)
                .where(Run.task_id == id)
                .order_by(Run.started_at.desc(), rowid(Run).desc())
                .limit(1)
                .correlate_except(Run)
                .scalar_subquery(),
                case(
                    (schedule.is_(None), TaskStatus.CANCELLED.value),
                    else_=TaskStatus.SCHEDULED.value,
                ),
            ),
        )
    )

    last_run_at: Mapped[str | None] = column_property(
        select(func.max(Run.started_at))
        .where(Run.task_id == id)
        .correlate_except(Run)
        .scalar_subquery(),
        deferred=True,
    )
    """When its latest run started."""

    @classmethod
    def startable(cls) -> ColumnElement[bool]:
        """Queued, or due without an unfinished run, and not disabled."""
        return ~cls.disabled & (
            cls.queued | ((cls.next_run_at <= now()) & cls.status.not_in(UNFINISHED))
        )

    def reschedule(self):
        """Called when a run starts and ends. Both set it to a future time, so missed
        ones run once, and ones due during a run of the same task are skipped."""
        self.next_run_at = None
        if self.schedule is not None and not self.disabled:
            zone = normalize_timezone(self.timezone)
            self.next_run_at = to_text(next_run(self.schedule, zone))
        self.updated_at = now()


class Log(Base):
    __tablename__ = "logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    """Also the order they were added in."""
    run_id: Mapped[str]
    log: Mapped[dict] = mapped_column(JSONText)
