import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Protocol

from ..db.orm import now, to_text
from ..db.store import Page
from .dto import (
    UNFINISHED,
    RunDetail,
    RunDTO,
    RunStatus,
    RunSummary,
    TaskDTO,
    TaskRef,
    TaskStatus,
    TokenTotals,
)
from .run_store import RunStore
from .task_store import TaskStore

TOKEN_CACHE_TTL = timedelta(hours=1)


class TaskNotFoundError(Exception):
    """The task, or the run, doesn't exist."""

    def __init__(self, message: str = "task not found"):
        super().__init__(message)


class RunNotFoundError(Exception):
    """The run doesn't exist. The run's page notices it, and says so."""

    def __init__(self, message: str = "run not found"):
        super().__init__(message)


class TaskConflictError(Exception):
    """The task exists, but its state doesn't allow the change. The message says why."""


class TokenCache(Protocol):
    def get(self, key: str) -> str | None: ...
    def set(self, key: str, value: str, expires_at: str): ...
    def delete(self, key: str): ...


def _token_cache_key(task_id: str) -> str:
    return f"task_tokens:{task_id}"


class TaskService:
    """Tasks and their runs, for the API, the worker and the agent's tools. Decides
    when runs start and end, and what that changes in their tasks."""

    def __init__(
        self,
        task_store: TaskStore,
        run_store: RunStore,
        context_window: Callable[[str], int] | None = None,
        cache: TokenCache | None = None,
        cache_now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        """`context_window` gives a model's window, for the runs the API lists.
        `cache` keeps tasks' token totals."""
        self._task_store = task_store
        self._run_store = run_store
        self._context_window = context_window
        self._cache = cache
        self._cache_now = cache_now

    def create_task(self, task: TaskDTO) -> str:
        return self._task_store.create_task(task)

    def start_next_run(self) -> RunDTO | None:
        """Continues the oldest interrupted run. Otherwise, starts a run of the task
        that's been due the longest, or of the oldest pending one if no scheduled task
        is due or pending."""
        if run := self._resume_next_run():
            return run
        for task in sorted(self._task_store.list_startable_tasks(), key=_run_order):
            assert task.id
            # None if it changed since it was listed, such as by being deleted
            if run := self._start_run(task.id):
                return run
        return None

    def _resume_next_run(self) -> RunDTO | None:
        for run in self._run_store.list_unfinished_runs():
            if run["status"] != RunStatus.INTERRUPTED:
                continue
            # False if it changed since it was listed, such as by being cancelled
            if not self._run_store.resume_run(run["id"]):
                continue
            task = self._task_store.get_task(run["task_id"])
            if task is None:
                self.finish_run(run["id"], RunStatus.FAILED, "The task was deleted")
                continue
            history = self._run_store.get_history(run["id"])
            return _to_run(run["id"], task, history, run["model"])
        return None

    def _start_run(self, task_id: str) -> RunDTO | None:
        task = self._task_store.mark_started(task_id)
        if task is None:
            return None
        run_id = self._run_store.create_run(task_id, task.model)
        # The API can delete a task until its run exists, but not after
        if self._task_store.get_task(task_id) is None:
            self._run_store.delete_run(run_id)
            return None
        return _to_run(run_id, task, None, task.model)

    def finish_run(self, run_id: str, status: RunStatus, result: str | None):
        """Does nothing if the run has already ended."""
        run = self._run_store.get_run(run_id)
        if run is None:
            return
        ended = self._run_store.update_run(
            run_id,
            status=status,
            result=result,
            finished_at=now(),
            if_status=UNFINISHED,
        )
        if not ended:
            return
        # The run's tokens are final now, so a total read before this is stale
        self._invalidate_tokens(run["task_id"])
        if status == RunStatus.FAILED:
            self._run_store.add_log(run_id, {"type": "error", "content": result or ""})
        elif status == RunStatus.CANCELLED:
            self._run_store.add_log(
                run_id, {"type": "cancelled", "content": "Cancelled by the user"}
            )
        # Times that passed during the run are skipped
        self._task_store.reschedule(run["task_id"])

    def list_unfinished_runs(self) -> list[str]:
        """Their IDs, oldest first, including interrupted ones."""
        return [run["id"] for run in self._run_store.list_unfinished_runs()]

    def has_active_run(self) -> bool:
        """Whether a run is running or cancelling."""
        active = (RunStatus.RUNNING, RunStatus.CANCELLING)
        return any(
            run["status"] in active for run in self._run_store.list_unfinished_runs()
        )

    def interrupt_run(self, run_id: str):
        """For when the worker stops during it. Does nothing if it isn't running."""
        if self._run_store.interrupt_run(run_id):
            self._run_store.add_log(
                run_id,
                {
                    "type": "interrupted",
                    "content": "The worker stopped. The run continues from here when"
                    " it starts again.",
                },
            )

    def recover_runs(self, max_interruptions: int):
        """For a worker that's starting, after deleting the sandboxes of unfinished
        runs. Running ones were interrupted, so they continue, unless they were
        interrupted `max_interruptions` times. Cancelling ones end. 0 disables the
        limit."""
        for run in self._run_store.list_unfinished_runs():
            if run["status"] == RunStatus.CANCELLING:
                self.finish_run(run["id"], RunStatus.CANCELLED, None)
            elif run["status"] == RunStatus.RUNNING:
                self.interrupt_run(run["id"])
        if max_interruptions <= 0:
            return
        for run in self._run_store.list_unfinished_runs():
            if run["interruptions"] >= max_interruptions:
                # Such as a run that makes the worker crash
                self.finish_run(
                    run["id"],
                    RunStatus.FAILED,
                    f"Stopped after the worker was interrupted {run['interruptions']}"
                    " times during this run",
                )

    def save_history(self, run_id: str, history: list[dict]):
        self._run_store.save_history(run_id, history)

    def get_run(self, run_id: str) -> RunDTO | None:
        """What the agent needs to do it."""
        run = self._run_store.get_run(run_id)
        if run is None:
            return None
        task = self._task_store.get_task(run["task_id"])
        return _to_run(run_id, task, None, run["model"]) if task else None

    def get_run_row(self, run_id: str) -> dict | None:
        """The run as it's stored, for the tools that read a run's context."""
        return self._run_store.get_run(run_id)

    def list_earlier_runs(
        self, task_id: str, current_id: str, limit: int, status: RunStatus | None
    ) -> list[RunSummary]:
        return self._run_store.list_earlier_runs(task_id, current_id, limit, status)

    def is_cancelling(self, run_id: str) -> bool:
        return self._run_store.is_cancelling(run_id)

    def add_log(self, run_id: str, log: dict):
        self._run_store.add_log(run_id, log)

    def list_tasks(
        self,
        limit: int,
        offset: int = 0,
        search: str = "",
        statuses: list[TaskStatus] | None = None,
        scheduled: bool | None = None,
        pinned: bool | None = None,
    ) -> Page[TaskDTO]:
        return self._task_store.list_tasks(
            limit, offset, search, statuses, scheduled, pinned
        )

    def get_task(self, task_id: str) -> TaskDTO:
        task = self._task_store.get_task(task_id)
        if task is None:
            raise TaskNotFoundError
        return task

    def get_task_tokens(self, task_id: str) -> TokenTotals:
        """The summed tokens of the task's runs, cached for an hour."""
        self.get_task(task_id)
        key = _token_cache_key(task_id)
        if self._cache is not None and (value := self._cache.get(key)) is not None:
            try:
                return TokenTotals(**json.loads(value))
            except ValueError, TypeError:
                pass  # A damaged entry is computed again
        totals = self._task_store.token_totals(task_id)
        if self._cache is not None:
            expires = to_text(self._cache_now().astimezone(UTC) + TOKEN_CACHE_TTL)
            value = json.dumps(
                {
                    "input_tokens": totals.input_tokens,
                    "output_tokens": totals.output_tokens,
                }
            )
            self._cache.set(key, value, expires)
        return totals

    def _invalidate_tokens(self, task_id: str):
        """So the next read sums the runs again."""
        if self._cache is not None:
            self._cache.delete(_token_cache_key(task_id))

    def update_task(self, task_id: str, fields: TaskDTO) -> TaskDTO:
        """Replaces every field, except `disabled` when it's None. Allowed while
        running, since a run copies the task when it starts."""
        if not self._task_store.update_task(task_id, fields):
            raise TaskNotFoundError
        return self.get_task(task_id)

    def set_pinned(self, task_id: str, pinned: bool) -> TaskDTO:
        if not self._task_store.set_pinned(task_id, pinned):
            raise TaskNotFoundError
        return self.get_task(task_id)

    def list_runs(
        self,
        task_id: str,
        limit: int,
        offset: int = 0,
        status: RunStatus | None = None,
        order: str = "desc",
    ) -> Page[RunSummary]:
        self.get_task(task_id)
        page = self._run_store.list_runs(task_id, limit, offset, status, order)
        if self._context_window is not None:
            for run in page["items"]:
                if run.model is not None:
                    run.context_window = self._context_window(run.model)
        return page

    def add_usage(
        self, run_id: str, input_tokens: int, output_tokens: int, context_tokens: int
    ):
        """Adds model calls' tokens to the run. A context of 0 keeps the saved one.
        Drops the task's cached totals, so the run's tokens show at the next read."""
        self._run_store.add_usage(run_id, input_tokens, output_tokens, context_tokens)
        if self._cache is not None and (run := self._run_store.get_run(run_id)):
            self._invalidate_tokens(run["task_id"])

    def get_run_logs(
        self,
        run_id: str,
        limit: int,
        offset: int = 0,
        order: str = "asc",
        search: str = "",
    ) -> dict:
        """A page of the run's logs, with the run they belong to. The run has no
        context_window, which the logs page doesn't show."""
        summary = self._run_summary(run_id)
        page = self._run_store.get_log_page(run_id, limit, offset, order, search)
        return {"run": summary} | page

    def search_run_logs(
        self, run_id: str, text: str, limit: int, offset: int = 0
    ) -> dict:
        """Logs that have the text, oldest first, with the run they belong to."""
        summary = self._run_summary(run_id)
        return {"run": summary} | self._run_store.search_logs(
            run_id, text, limit, offset
        )

    def _run_summary(self, run_id: str) -> RunSummary:
        summary = self._run_store.get_run_summary(run_id)
        if summary is None:
            raise RunNotFoundError
        return summary

    def get_run_detail(self, run_id: str) -> RunDetail:
        """A run as its own page shows it, with the task it belongs to."""
        summary = self._run_summary(run_id)
        run = self._run_store.get_run(run_id)
        assert run
        task = self.get_task(run["task_id"])
        assert task.id
        detail = RunDetail(
            **vars(summary),
            task=TaskRef(id=task.id, title=task.title, instruction=task.instruction),
        )
        if self._context_window is not None and detail.model is not None:
            detail.context_window = self._context_window(detail.model)
        return detail

    def get_latest_run_log(self, run_id: str) -> dict | None:
        if self._run_store.get_run(run_id) is None:
            raise RunNotFoundError
        return self._run_store.get_latest_log(run_id)

    def retry_task(self, task_id: str):
        if self._task_store.retry_task(task_id):
            return
        if self.get_task(task_id).disabled:
            raise TaskConflictError("Enable the task to run it")
        raise TaskConflictError("Only a finished task can be rerun")

    def cancel_task(self, task_id: str):
        """Stops a pending or running task. A schedule's later runs still happen."""
        self._check_changed(
            self._task_store.cancel_task(task_id),
            task_id,
            "Only a pending or running task can be cancelled",
        )

    def disable_task(self, task_id: str):
        """Stops a schedule's later runs. Its current run, if any, continues."""
        self._set_disabled(task_id, True)

    def enable_task(self, task_id: str):
        self._set_disabled(task_id, False)

    def delete_task(self, task_id: str):
        self._check_changed(
            self._task_store.delete_task(task_id),
            task_id,
            "A running task can't be deleted",
        )

    def delete_tasks(self, task_ids: list[str]) -> list[str]:
        """Keeps running tasks without stopping the others, and ignores missing ones.
        Returns the ones it kept."""
        return [
            task_id
            for task_id in dict.fromkeys(task_ids)
            if not self._task_store.delete_task(task_id)
            and self._task_store.get_task(task_id) is not None
        ]

    def _set_disabled(self, task_id: str, disabled: bool):
        if self._task_store.set_disabled(task_id, disabled):
            return
        task = self.get_task(task_id)
        # Already as asked
        if task.schedule is not None and task.disabled == disabled:
            return
        raise TaskConflictError("Only a scheduled task can be disabled or enabled")

    def _check_changed(self, changed: bool, task_id: str, conflict: str):
        if not changed:
            self.get_task(task_id)
            raise TaskConflictError(conflict)


def _run_order(task: TaskDTO) -> tuple:
    """Scheduled tasks first, due the longest first, then the oldest one-time ones."""
    if task.schedule is None:
        return (1, "", task.created_at or "")
    return (0, task.next_run_at or "", task.created_at or "")


def _to_run(
    run_id: str, task: TaskDTO, history: list[dict] | None, model: str | None
) -> RunDTO:
    assert task.id
    return RunDTO(
        id=run_id,
        task_id=task.id,
        instruction=task.instruction,
        repo=task.repo,
        repos=task.repos,
        model=model,
        system_prompt=task.system_prompt,
        timeout_minutes=task.timeout_minutes,
        history=history,
    )
