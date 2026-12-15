import uuid

from sqlalchemy import Select, case, delete, func, select, update

from ..db.orm import contains, now, rowid
from ..db.store import BaseStore, Page, Row, rows_changed
from .db_models import Log, Run, Task
from .dto import UNFINISHED, RunStatus, TaskDTO, TaskStatus, TokenTotals
from .schedule import normalize_timezone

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
    Task.pinned,
    Task.pinned_at,
    Task.created_at,
    Task.updated_at,
)


class TaskStore(BaseStore):
    """Stores tasks. RunStore runs the queued and due ones."""

    def create_task(self, fields: TaskDTO) -> str:
        task = Task(
            id=str(uuid.uuid4()),
            queued=fields.schedule is None,
            disabled=bool(fields.disabled) and fields.schedule is not None,
            pinned=False,
            created_at=now(),
            **_editable_fields(fields),
        )
        task.reschedule()
        task.updated_at = task.created_at
        with self._session() as session:
            session.add(task)
        return task.id

    def update_task(self, task_id: str, fields: TaskDTO) -> bool:
        """Replaces what the task's next run does. A run in progress continues, and
        then the new schedule decides the next one. Returns False if it doesn't exist."""
        with self._transaction() as session:
            task = session.get(Task, task_id)
            if task is None:
                return False
            becoming_one_time = task.schedule is not None and fields.schedule is None
            becoming_scheduled = task.schedule is None and fields.schedule is not None
            disabled = task.disabled if fields.disabled is None else fields.disabled
            for name, value in _editable_fields(fields).items():
                setattr(task, name, value)
            # Removing the schedule makes it a one-time task, which can't be disabled
            task.disabled = disabled and fields.schedule is not None
            queued = task.queued and not task.disabled
            # Like creating a scheduled task: not queued for a run right away
            if becoming_scheduled:
                queued = False
            # Like creating a one-time task: queued if it never ran, so it isn't
            # cancelled, which can't run
            if becoming_one_time and not task.queued:
                runs = session.scalar(
                    select(func.count()).where(Run.task_id == task_id)
                )
                if runs == 0:
                    queued = True
            task.queued = queued
            task.reschedule()
        return True

    def set_disabled(self, task_id: str, disabled: bool) -> bool:
        """Disabling takes it out of the queue and stops its schedule; a run in
        progress continues. Enabling schedules its next run from now, so missed ones
        don't run. Returns False if it doesn't exist, has no schedule, or already is."""
        with self._transaction() as session:
            task = session.get(Task, task_id)
            if task is None or task.schedule is None or task.disabled == disabled:
                return False
            task.disabled = disabled
            task.queued = task.queued and not disabled
            task.reschedule()
        return True

    def get_task(self, task_id: str) -> TaskDTO | None:
        with self._session() as session:
            row = session.execute(select(*COLUMNS).where(Task.id == task_id)).first()
        return to_task(dict(row._mapping)) if row else None

    def token_totals(self, task_id: str) -> TokenTotals:
        """Of all the task's runs."""
        with self._session() as session:
            row = session.execute(
                select(
                    func.coalesce(func.sum(Run.input_tokens), 0),
                    func.coalesce(func.sum(Run.output_tokens), 0),
                ).where(Run.task_id == task_id)
            ).one()
        return TokenTotals(input_tokens=row[0], output_tokens=row[1])

    def list_tasks(
        self,
        limit: int,
        offset: int = 0,
        search: str = "",
        statuses: list[TaskStatus] | None = None,
        scheduled: bool | None = None,
        pinned: bool | None = None,
    ) -> Page[TaskDTO]:
        """A page of matching tasks, last changed first, and the total. Searches the
        title, instruction and repositories."""
        query: Select = select(*COLUMNS, Task.last_run_at).where(
            # repos is the list as JSON, so this finds any of them
            contains(search, Task.title, Task.instruction, Task.repo, Task.repos)
        )
        if statuses:
            query = query.where(Task.status.in_(statuses))
        if scheduled is not None:
            has_schedule = Task.schedule.is_not(None)
            query = query.where(has_schedule if scheduled else ~has_schedule)
        if pinned is not None:
            query = query.where(Task.pinned == pinned)
        order = (Task.updated_at.desc(), Task.created_at.desc(), rowid(Task).desc())
        page = self._get_page(query, order, limit, offset)
        return {
            "items": [to_task(row) for row in page["items"]],
            "total": page["total"],
        }

    def set_pinned(self, task_id: str, pinned: bool) -> bool:
        """Returns False if the task doesn't exist."""
        with self._session() as session:
            changed = rows_changed(
                session,
                update(Task)
                .where(Task.id == task_id)
                .values(pinned=pinned, pinned_at=now() if pinned else None),
            )
        return changed > 0

    def set_pinned_at(self, task_id: str, pinned_at: str):
        """Changes a pinned task's place among the pinned ones."""
        with self._session() as session:
            rows_changed(
                session,
                update(Task)
                .where(Task.id == task_id, Task.pinned)
                .values(pinned_at=pinned_at),
            )

    def list_startable_tasks(self) -> list[TaskDTO]:
        """The tasks a run can start for: see Task.startable."""
        query = (
            select(*COLUMNS)
            .where(Task.startable())
            .order_by(
                case((Task.schedule.is_(None), 1), else_=0),
                Task.next_run_at,
                Task.created_at,
            )
        )
        with self._session() as session:
            return [to_task(dict(row)) for row in session.execute(query).mappings()]

    def mark_started(self, task_id: str) -> TaskDTO | None:
        """Takes it out of the queue and schedules its next run, so missed times run
        once. Returns it as it was, or None if it can't start: see Task.startable."""
        # Locks the DB first, so it can't change between the check and the write
        with self._transaction() as session:
            row = session.execute(
                select(*COLUMNS).where(Task.id == task_id, Task.startable())
            ).first()
            if row is None:
                return None
            task = session.get(Task, task_id)
            assert task
            task.queued = False
            task.reschedule()
        return to_task(dict(row._mapping))

    def reschedule(self, task_id: str):
        """Sets its next run from now, so times during a run are skipped. Does nothing
        if it doesn't exist."""
        with self._transaction() as session:
            if task := session.get(Task, task_id):
                task.reschedule()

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
                .where(Run.task_id == task_id, Run.status.in_(UNFINISHED))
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
        unfinished = (TaskStatus.PENDING, *UNFINISHED)
        with self._session() as session:
            changed = rows_changed(
                session,
                update(Task)
                .where(
                    Task.id == task_id,
                    ~Task.disabled,
                    Task.status.not_in(unfinished),
                )
                .values(queued=True, updated_at=now()),
            )
        return changed > 0

    def delete_task(self, task_id: str) -> bool:
        """Also deletes its runs and logs. Returns False if the task doesn't exist or has
        an unfinished run."""
        with self._session() as session:
            # One statement, so a worker can't start the task between check and delete
            deleted = rows_changed(
                session,
                delete(Task).where(Task.id == task_id, Task.status.not_in(UNFINISHED)),
            )
            if not deleted:
                return False
            runs = select(Run.id).where(Run.task_id == task_id)
            rows_changed(session, delete(Log).where(Log.run_id.in_(runs)))
            rows_changed(session, delete(Run).where(Run.task_id == task_id))
        return True


def to_task(row: Row) -> TaskDTO:
    return TaskDTO(
        id=row["id"],
        title=row["title"],
        instruction=row["instruction"],
        system_prompt=row["system_prompt"],
        repos=row["repos"] or [],
        repo=row["repo"],
        model=row["model"],
        timeout_minutes=row["timeout_minutes"],
        status=TaskStatus(row["status"]),
        schedule=row["schedule"],
        timezone=row["timezone"],
        next_run_at=row["next_run_at"],
        disabled=row["disabled"],
        pinned=row["pinned"],
        pinned_at=row["pinned_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        last_run_at=row.get("last_run_at"),
    )


def _editable_fields(task: TaskDTO) -> dict:
    """What the user can change."""
    return {
        "title": task.title,
        "instruction": task.instruction,
        "system_prompt": task.system_prompt,
        # Runs from before `repos` read it
        "repo": task.repos[0] if task.repos else None,
        "repos": list(task.repos),
        "base_branch": None,
        "model": task.model,
        "timeout_minutes": task.timeout_minutes,
        "schedule": task.schedule,
        "timezone": (
            normalize_timezone(task.timezone) if task.schedule is not None else None
        ),
    }
