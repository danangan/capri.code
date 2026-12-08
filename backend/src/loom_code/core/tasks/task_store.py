import uuid

from sqlalchemy import Select, delete, select, update

from ..db.orm import contains, now, rowid
from ..db.store import BaseStore, rows_changed
from .db_models import Log, Run, Task
from .dto import RunStatus, TaskFields, TaskStatus

COLUMNS = (
    Task.id,
    Task.title,
    Task.instruction,
    Task.system_prompt,
    Task.repo,
    Task.repos,
    Task.model,
    Task.timeout_minutes,
    Task.status,
    Task.schedule,
    Task.timezone,
    Task.next_run_at,
    Task.disabled,
    Task.created_at,
    Task.updated_at,
)


class TaskStore(BaseStore):
    """Stores tasks. RunStore runs the queued and due ones."""

    def create_task(self, fields: TaskFields) -> str:
        task = Task(
            id=str(uuid.uuid4()),
            queued=fields.schedule is None,
            disabled=bool(fields.disabled) and fields.schedule is not None,
            created_at=now(),
            **_editable_fields(fields),
        )
        task.reschedule()
        task.updated_at = task.created_at
        with self._session() as session:
            session.add(task)
        return task.id

    def update_task(self, task_id: str, fields: TaskFields) -> bool:
        """Replaces what the task's next run does. A run in progress continues, and
        then the new schedule decides the next one. Returns False if it doesn't exist."""
        with self._transaction() as session:
            task = session.get(Task, task_id)
            if task is None:
                return False
            for name, value in _editable_fields(fields).items():
                setattr(task, name, value)
            if fields.disabled is not None:
                task.disabled = fields.disabled
            # Removing the schedule makes it a one-time task, which can't be disabled
            task.disabled = task.disabled and fields.schedule is not None
            task.reschedule()
        return True

    def set_disabled(self, task_id: str, disabled: bool) -> bool:
        """Disabling takes it out of the queue and stops its schedule; a run in
        progress continues. Enabling schedules its next run from now, so missed ones
        don't run. Returns False if it doesn't exist or has no schedule."""
        with self._transaction() as session:
            task = session.scalars(
                select(Task).where(Task.id == task_id, Task.schedule.is_not(None))
            ).first()
            if task is None:
                return False
            if task.disabled != disabled:
                task.disabled = disabled
                task.queued = task.queued and not disabled
                task.reschedule()
        return True

    def get_task(self, task_id: str) -> dict | None:
        with self._session() as session:
            row = session.execute(select(*COLUMNS).where(Task.id == task_id)).first()
        return dict(row._mapping) if row else None

    def list_tasks(
        self,
        limit: int,
        offset: int = 0,
        search: str = "",
        status: TaskStatus | None = None,
        scheduled: bool | None = None,
    ) -> dict:
        """Returns a page of matching tasks, newest first, and the total number of them.
        Searches the title, instruction and repo."""
        query: Select = select(*COLUMNS).where(
            contains(
                search,
                Task.title,
                Task.instruction,
                Task.repo,
            )
        )
        if status is not None:
            query = query.where(Task.status == status)
        if scheduled is not None:
            has_schedule = Task.schedule.is_not(None)
            query = query.where(has_schedule if scheduled else ~has_schedule)
        order = (Task.created_at.desc(), rowid(Task).desc())
        return self._get_page(query, order, limit, offset)

    def cancel_task(self, task_id: str) -> bool:
        """Takes a pending task out of the queue, or asks the worker to cancel its run.
        Returns False if it's neither pending nor running. Schedules continue."""
        # Locks the DB first, so a worker can't start or finish a run in between
        with self._transaction() as session:
            changed = rows_changed(
                session,
                update(Task)
                .where(Task.id == task_id, Task.queued)
                .values(queued=False),
            ) or rows_changed(
                session,
                update(Run)
                .where(
                    Run.task_id == task_id,
                    Run.status.in_((RunStatus.RUNNING, RunStatus.CANCELLING)),
                )
                .values(status=RunStatus.CANCELLING),
            )
            if changed:
                rows_changed(
                    session,
                    update(Task).where(Task.id == task_id).values(updated_at=now()),
                )
        return changed > 0

    def retry_task(self, task_id: str) -> bool:
        """Queues another run of a finished task, including a successful one. Returns
        False if it's disabled, still running, cancelling or already queued."""
        unfinished = (TaskStatus.RUNNING, TaskStatus.CANCELLING, TaskStatus.PENDING)
        with self._session() as session:
            return (
                rows_changed(
                    session,
                    update(Task)
                    .where(
                        Task.id == task_id,
                        ~Task.disabled,
                        Task.status.not_in(unfinished),
                    )
                    .values(queued=True, updated_at=now()),
                )
                > 0
            )

    def delete_task(self, task_id: str) -> bool:
        """Also deletes its runs and logs. Returns False if the task doesn't exist or is
        running."""
        running = (TaskStatus.RUNNING, TaskStatus.CANCELLING)
        with self._session() as session:
            # One statement, so a worker can't start the task between check and delete
            deleted = rows_changed(
                session,
                delete(Task).where(Task.id == task_id, Task.status.not_in(running)),
            )
            if not deleted:
                return False
            runs = select(Run.id).where(Run.task_id == task_id)
            rows_changed(session, delete(Log).where(Log.run_id.in_(runs)))
            rows_changed(session, delete(Run).where(Run.task_id == task_id))
        return True


def _editable_fields(task: TaskFields) -> dict:
    return {
        "title": task.title,
        "instruction": task.instruction,
        "system_prompt": task.system_prompt,
        # Runs from before `repos` read it
        "repo": task.repos[0] if task.repos else None,
        "repos": task.repos,
        "base_branch": None,
        "model": task.model,
        "timeout_minutes": task.timeout_minutes,
        "schedule": task.schedule,
        "timezone": task.timezone if task.schedule else None,
    }
