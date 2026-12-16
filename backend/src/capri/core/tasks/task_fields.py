"""What a create or an edit of a task sends, and how it's checked. The API and the
agent's task tools both use it."""

import re
from dataclasses import dataclass, replace

from .dto import DEFAULT_TIMEOUT_MINUTES, MAX_TIMEOUT_MINUTES, TaskDTO
from .schedule import check_cron, check_timezone, normalize_timezone

_REPO = re.compile(r"[\w.-]+/[\w.-]+", re.ASCII)


def valid_repo(repo: str) -> bool:
    """Whether it's a GitHub repository in owner/name form, without a URL or a branch."""
    return _REPO.fullmatch(repo) is not None


class TaskValidationError(ValueError):
    """A field a user or the agent set that the task can't take. The API returns it as a
    422, and the task tools hand it back to the model."""


@dataclass(frozen=True)
class TaskFields:
    """A task as a create or an edit sends it."""

    instruction: str = ""
    title: str | None = None
    repos: list[str] | None = None
    repo: str | None = None
    system_prompt: str | None = None
    model: str = ""
    timeout_minutes: int | None = None
    schedule: str | None = None
    timezone: str | None = None
    disabled: bool | None = None


@dataclass(frozen=True)
class TaskChange:
    """The part of a task an edit changes: a field that isn't None is set to it, and
    one that is None keeps the task's value. Empty strings still count as set, so
    validation can refuse them."""

    title: str | None = None
    instruction: str | None = None
    repos: list[str] | None = None
    system_prompt: str | None = None
    model: str | None = None
    timeout_minutes: int | None = None
    schedule: str | None = None
    timezone: str | None = None

    def apply(self, fields: TaskFields) -> TaskFields:
        """A schedule of "" removes the schedule, which turns a scheduled task into a
        one-time one, and takes the time zone with it."""
        changed = {
            name: value
            for name in (
                "title",
                "instruction",
                "repos",
                "system_prompt",
                "model",
                "timeout_minutes",
            )
            if (value := getattr(self, name)) is not None
        }
        fields = replace(fields, **changed)
        if self.schedule is not None:
            if self.schedule.strip():
                fields = replace(fields, schedule=self.schedule)
            else:
                fields = replace(fields, schedule=None, timezone=None)
        if self.timezone is not None and fields.schedule is not None:
            fields = replace(fields, timezone=self.timezone)
        return fields


def fields_of(task: TaskDTO) -> TaskFields:
    """What an edit starts from: everything the user can change in a task."""
    return TaskFields(
        title=task.title,
        instruction=task.instruction,
        repos=task.repos,
        system_prompt=task.system_prompt,
        model=task.model or "",
        timeout_minutes=task.timeout_minutes,
        schedule=task.schedule,
        timezone=task.timezone,
    )


def validate_task(fields: TaskFields, current: str | None = None) -> TaskDTO:
    """Checks what a create or an edit sets, as the task form and the API do. `current`
    is the task's saved schedule in an edit, which it may keep even if check_cron no
    longer accepts it."""
    title = None
    if fields.title is not None:
        title = fields.title.strip()
        # In bytes, as backend-go counts them
        if not title or len(title.encode()) > 80:
            raise TaskValidationError("title must be between 1 and 80 characters")
    instruction = fields.instruction.strip()
    if not instruction:
        raise TaskValidationError("instruction must not be empty")
    repos = fields.repos or ([fields.repo] if fields.repo is not None else [])
    if not all(valid_repo(repo) for repo in repos):
        raise TaskValidationError("repo must be owner/name")
    system_prompt = None
    if fields.system_prompt is not None:
        system_prompt = fields.system_prompt.strip()
        if not system_prompt or len(system_prompt.encode()) > 20_000:
            raise TaskValidationError(
                "system_prompt must be between 1 and 20000 characters"
            )
    model = fields.model.strip()
    if not model:
        raise TaskValidationError("model must not be empty")
    timeout = DEFAULT_TIMEOUT_MINUTES
    if fields.timeout_minutes is not None:
        if not 1 <= fields.timeout_minutes <= MAX_TIMEOUT_MINUTES:
            raise TaskValidationError(
                f"timeout_minutes must be between 1 and {MAX_TIMEOUT_MINUTES}"
            )
        timeout = fields.timeout_minutes
    # A missing time zone and an empty one both mean UTC
    timezone = normalize_timezone(fields.timezone)
    try:
        check_timezone(timezone)
    except ValueError:
        raise TaskValidationError("timezone must be a known time zone") from None
    schedule = None
    if fields.schedule is not None:
        text = fields.schedule.strip()
        try:
            schedule = check_cron(text)
        except ValueError as e:
            if current is None or " ".join(text.split()) != current:
                raise TaskValidationError(str(e)) from None
            schedule = current
    if fields.disabled and schedule is None:
        raise TaskValidationError("only a scheduled task can be disabled")
    return TaskDTO(
        instruction=instruction,
        title=title,
        repos=list(repos),
        system_prompt=system_prompt,
        model=model,
        timeout_minutes=timeout,
        schedule=schedule,
        timezone=timezone if schedule is not None else None,
        disabled=fields.disabled,
    )
