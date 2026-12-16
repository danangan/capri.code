"""The agent's tools for its own run and its task's earlier ones. They read the runs
table only, so they need no sandbox. A task run gets them; a chat has no run."""

import json
from dataclasses import asdict, is_dataclass
from datetime import UTC, datetime

from .dto import RunStatus
from .service import TaskService

DEFAULT_MAX_RUNS = 10
MAX_RUNS = 50
"""The most get_previous_runs lists at once, so a task with many runs can't fill the
context window."""


class RunContextTools:
    def __init__(self, task_service: TaskService, run_id: str, max_runs: int = 0):
        self._tasks = task_service
        self.run_id = run_id
        self._max_runs = max_runs

    def current(self) -> str:
        """get_current_run: this run."""
        run = self._current()
        detail = {
            "run_id": run["id"],
            "task_id": run["task_id"],
            "status": run["status"],
            "started_at": run["started_at"],
            "elapsed": elapsed(run["started_at"], run["finished_at"]),
        }
        if run["finished_at"] is not None:
            detail["finished_at"] = run["finished_at"]
        return to_json(detail)

    def previous(self, limit: int = 0, status: str = "") -> str:
        """get_previous_runs: this task's earlier runs, newest first."""
        run = self._current()
        limit = self._limit(limit)
        run_status = None
        if status:
            if status not in set(RunStatus):
                raise ValueError(f'there\'s no status called "{status}"')
            run_status = RunStatus(status)
        runs = self._tasks.list_earlier_runs(
            run["task_id"], run["id"], limit, run_status
        )
        if not runs:
            if run_status is None:
                return "This is the task's first run, so it has no earlier ones."
            return f'This task has no earlier run with the status "{status}".'
        lines = [
            f"- {r.id}: {r.status}, started {r.started_at}, took"
            f" {elapsed(r.started_at, r.finished_at)}"
            for r in runs
        ]
        return f"Earlier runs of this task, newest first ({len(runs)}):\n" + "\n".join(
            lines
        )

    def detail(self, run_id: str) -> str:
        """get_run_detail: one of this task's runs. Refuses another task's."""
        current = self._current()
        run = self._tasks.get_run_row(run_id)
        if run is None:
            raise ValueError(f'there\'s no run with the ID "{run_id}"')
        if run["task_id"] != current["task_id"]:
            raise ValueError(
                f"run {run_id} isn't this task's, so you can't read it. Use"
                " get_previous_runs for this task's runs"
            )
        detail = {
            "run_id": run["id"],
            "task_id": run["task_id"],
            "status": run["status"],
            "started_at": run["started_at"],
            "elapsed": elapsed(run["started_at"], run["finished_at"]),
            "input_tokens": run["input_tokens"],
            "output_tokens": run["output_tokens"],
        }
        if run["finished_at"] is not None:
            detail["finished_at"] = run["finished_at"]
        if run["result"] is not None:
            detail["result"] = run["result"]
        return to_json(detail)

    def _current(self) -> dict:
        run = self._tasks.get_run_row(self.run_id)
        if run is None:
            raise ValueError("this run isn't in the database")
        return run

    def _limit(self, limit: int) -> int:
        """DEFAULT_MAX_RUNS without one, and never more than MAX_RUNS."""
        most = self._max_runs if 0 < self._max_runs <= MAX_RUNS else MAX_RUNS
        return DEFAULT_MAX_RUNS if limit <= 0 else min(limit, most)


def elapsed(started_at: str, finished_at: str | None) -> str:
    """How long a run took, or has been going if it has no finish time."""
    try:
        start = datetime.fromisoformat(started_at)
        end = datetime.fromisoformat(finished_at) if finished_at else datetime.now(UTC)
        seconds = int((end - start).total_seconds())
    except ValueError, TypeError:
        return "unknown"
    if seconds < 0:
        return "unknown"
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 60 * 60:
        return f"{seconds // 60}m"
    return f"{seconds // 3600}h{(seconds // 60) % 60}m"


def to_json(value: object) -> str:
    return json.dumps(value, default=_plain, separators=(",", ":"), ensure_ascii=False)


def _plain(value: object) -> object:
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    raise TypeError(f"{type(value).__name__} isn't JSON")
