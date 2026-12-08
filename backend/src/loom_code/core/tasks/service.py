from collections.abc import Callable
from dataclasses import replace

from .dto import RunStatus, TaskFields, TaskStatus
from .run_store import RunStore
from .task_store import TaskStore


class TaskNotFoundError(Exception):
    """The task, or the run, doesn't exist."""


class TaskConflictError(Exception):
    """The task exists, but its state doesn't allow the change. The message says why."""


class TaskService:
    """What the API does with tasks and their runs. The worker starts and ends runs
    with RunStore."""

    def __init__(
        self,
        task_store: TaskStore,
        run_store: RunStore,
        get_default_model: Callable[[], str | None],
    ):
        self._task_store = task_store
        self._run_store = run_store
        self._get_default_model = get_default_model

    def create_task(self, fields: TaskFields) -> str:
        """A worker runs it, since it takes minutes. Without a schedule, it runs once,
        right away. A model of None is the LLM server's current default."""
        return self._task_store.create_task(self._with_model(fields))

    def list_tasks(
        self,
        limit: int,
        offset: int,
        search: str,
        status: TaskStatus | None,
        scheduled: bool | None,
    ) -> dict:
        return self._task_store.list_tasks(
            limit, offset, search.strip(), status, scheduled
        )

    def get_task(self, task_id: str) -> dict:
        task = self._task_store.get_task(task_id)
        if task is None:
            raise TaskNotFoundError
        return task

    def update_task(self, task_id: str, fields: TaskFields) -> dict:
        """Replaces every field, except `disabled` when it's None. Allowed while
        running, since a run copies the task when it starts."""
        if not self._task_store.update_task(task_id, self._with_model(fields)):
            raise TaskNotFoundError
        return self.get_task(task_id)

    def list_runs(
        self,
        task_id: str,
        limit: int,
        offset: int,
        status: RunStatus | None,
        order: str,
    ) -> dict:
        self.get_task(task_id)
        return self._run_store.list_runs(task_id, limit, offset, status, order)

    def get_run_logs(self, run_id: str, after: int) -> list[dict]:
        if self._run_store.get_run_input(run_id) is None:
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

    def _with_model(self, fields: TaskFields) -> TaskFields:
        # Records the default now, so a later config change doesn't affect queued tasks
        if fields.model is not None:
            return fields
        return replace(fields, model=self._get_default_model())
