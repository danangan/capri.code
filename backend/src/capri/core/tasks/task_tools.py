"""The chat agent's tools to create and edit tasks, checked as POST /tasks and
PATCH /tasks/{task_id} check them. A task's status, pin and disabled state keep their
own actions, so the tools can't change them."""

from .run_context import to_json
from .service import TaskService
from .task_fields import TaskChange, TaskFields, fields_of, validate_task


class TaskTools:
    def __init__(self, task_service: TaskService):
        self._tasks = task_service

    def create(self, fields: TaskFields) -> str:
        """create_task: the new task's ID, title and status."""
        task_id = self._tasks.create_task(validate_task(fields))
        task = self._tasks.get_task(task_id)
        return to_json({"id": task.id, "title": task.title, "status": task.status})

    def edit(self, task_id: str, change: TaskChange) -> str:
        """edit_task: the task with the change applied, as PATCH applies it."""
        existing = self._tasks.get_task(task_id)
        task = validate_task(change.apply(fields_of(existing)), existing.schedule)
        return to_json(self._tasks.update_task(task_id, task).to_json())
