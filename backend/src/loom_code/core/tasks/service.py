from ..db.orm import now
from ..db.store import Page, Row
from .dto import UNFINISHED, RunDTO, RunStatus, TaskDTO, TaskStatus
from .run_store import RunStore
from .task_store import TaskStore


class TaskNotFoundError(Exception):
    """The task, or the run, doesn't exist."""


class TaskConflictError(Exception):
    """The task exists, but its state doesn't allow the change. The message says why."""


class TaskService:
    """Tasks and their runs, for the API and the worker. Decides when runs start and
    end, and what that changes in their tasks."""

    def __init__(
        self,
        task_store: TaskStore,
        run_store: RunStore,
    ):
        self._task_store = task_store
        self._run_store = run_store

    def create_task(self, task: TaskDTO) -> str:
        return self._task_store.create_task(task)

    def start_next_run(self) -> RunDTO | None:
        """Continues the oldest interrupted run. Otherwise, starts a run of the task
        that's been due the longest, or of the oldest pending one if no scheduled task
        is due or pending."""
        if run := self._resume_next_run():
            return run
        tasks = [_to_task(row) for row in self._task_store.list_startable_tasks()]
        for task in sorted(tasks, key=_run_order):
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
            return _to_run(run["id"], task, history)
        return None

    def _start_run(self, task_id: str) -> RunDTO | None:
        task = self._task_store.mark_started(task_id)
        if task is None:
            return None
        run_id = self._run_store.create_run(task_id)
        # The API can delete a task until its run exists, but not after
        if self._task_store.get_task(task_id) is None:
            self._run_store.delete_run(run_id)
            return None
        return _to_run(run_id, task)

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
        if status == RunStatus.FAILED:
            self._run_store.add_log(run_id, {"type": "error", "content": result})
        elif status == RunStatus.CANCELLED:
            self._run_store.add_log(
                run_id, {"type": "cancelled", "content": "Cancelled by the user"}
            )
        # Times that passed during the run are skipped
        self._task_store.reschedule(run["task_id"])

    def list_unfinished_runs(self) -> list[str]:
        """Their IDs, oldest first, including interrupted ones."""
        return [run["id"] for run in self._run_store.list_unfinished_runs()]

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
        interrupted more than `max_interruptions` times. Cancelling ones end."""
        for run in self._run_store.list_unfinished_runs():
            if run["status"] == RunStatus.CANCELLING:
                self.finish_run(run["id"], RunStatus.CANCELLED, None)
            elif run["status"] == RunStatus.RUNNING:
                self.interrupt_run(run["id"])
        for run in self._run_store.list_unfinished_runs():
            if run["interruptions"] > max_interruptions:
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
        task = run and self._task_store.get_task(run["task_id"])
        return _to_run(run_id, task) if task else None

    def is_cancelling(self, run_id: str) -> bool:
        return self._run_store.is_cancelling(run_id)

    def add_log(self, run_id: str, log: dict):
        self._run_store.add_log(run_id, log)

    def list_tasks(
        self,
        limit: int,
        offset: int,
        search: str,
        status: list[TaskStatus] | None,
        scheduled: bool | None,
    ) -> Page[TaskDTO]:
        page = self._task_store.list_tasks(
            limit, offset, search.strip(), status, scheduled
        )
        return Page(items=[_to_task(row) for row in page["items"]], total=page["total"])

    def get_task(self, task_id: str) -> dict:
        task = self._task_store.get_task(task_id)
        if task is None:
            raise TaskNotFoundError
        return task

    def update_task(self, task_id: str, fields: TaskDTO) -> dict:
        """Replaces every field, except `disabled` when it's None. Allowed while
        running, since a run copies the task when it starts."""
        if not self._task_store.update_task(task_id, fields):
            raise TaskNotFoundError
        return self.get_task(task_id)

    def list_runs(
        self,
        task_id: str,
        limit: int,
        offset: int,
        status: RunStatus | None,
        order: str,
    ) -> Page[Row]:
        self.get_task(task_id)
        return self._run_store.list_runs(task_id, limit, offset, status, order)

    def get_run_logs(self, run_id: str, after: int) -> list[dict]:
        if self._run_store.get_run(run_id) is None:
            raise TaskNotFoundError
        return self._run_store.get_logs(run_id, after)

    def retry_task(self, task_id: str):
        if self._task_store.retry_task(task_id):
            return
        if self.get_task(task_id)["disabled"]:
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
        self._check_changed(
            self._task_store.set_disabled(task_id, disabled),
            task_id,
            "Only a scheduled task can be disabled or enabled",
        )

    def _check_changed(self, changed: bool, task_id: str, conflict: str):
        if not changed:
            self.get_task(task_id)
            raise TaskConflictError(conflict)


def _to_task(row: Row) -> TaskDTO:
    return TaskDTO(
        id=row["id"],
        title=row["title"],
        instruction=row["instruction"],
        system_prompt=row["system_prompt"],
        repos=row["repos"],
        model=row["model"],
        timeout_minutes=row["timeout_minutes"],
        status=TaskStatus(row["status"]),
        schedule=row["schedule"],
        timezone=row["timezone"],
        next_run_at=row["next_run_at"],
        disabled=row["disabled"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _run_order(task: TaskDTO) -> tuple:
    """Scheduled tasks first, due the longest first, then the oldest one-time ones."""
    return (task.schedule is None, task.next_run_at or "", task.created_at or "")


def _to_run(run_id: str, task: Row, history: list[dict] | None = None) -> RunDTO:
    return RunDTO(
        id=run_id,
        task_id=task["id"],
        instruction=task["instruction"],
        repo=task["repo"],
        repos=task["repos"],
        model=task["model"],
        system_prompt=task["system_prompt"],
        timeout_minutes=task["timeout_minutes"],
        history=history,
    )
