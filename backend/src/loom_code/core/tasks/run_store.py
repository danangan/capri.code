import json
import re
import uuid
from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..database.orm import now, rowid, to_text
from ..database.store import Store
from ..security.redaction import redact_log
from .models import RunStatus
from .schedule import next_run
from .tables import Log, Run, Task

UNFINISHED = (RunStatus.RUNNING, RunStatus.CANCELLING)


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


def _run_input(run_id: str, task: Task) -> RunInput:
    return RunInput(
        id=run_id,
        task_id=task.id,
        instruction=task.instruction,
        repo=task.repo,
        repos=task.repos,
        model=task.model,
        system_prompt=task.system_prompt,
        timeout_minutes=task.timeout_minutes,
    )


class RunStore(Store):
    """Starts and ends runs, and stores their logs."""

    def start_next_run(self) -> RunInput | None:
        """Starts a run of the task that's been due the longest, or of the oldest
        pending one if no scheduled task is due or pending."""
        # Locks the DB first, so the task can't be deleted or started twice in between
        with self._transaction() as session:
            task = session.scalars(
                select(Task)
                .where(
                    Task.queued
                    | ((Task.next_run_at <= now()) & Task.status.not_in(UNFINISHED))
                )
                .order_by(Task.schedule.is_(None), Task.next_run_at, Task.created_at)
                .limit(1)
            ).first()
            if task is None:
                return None
            run_id = str(uuid.uuid4())
            session.add(
                Run(
                    id=run_id,
                    task_id=task.id,
                    status=RunStatus.RUNNING,
                    started_at=now(),
                )
            )
            task.queued = False
            _set_next_run(task)
        return _run_input(run_id, task)

    def get_task_model(self, task_id: str) -> str | None:
        with self._session() as session:
            return session.scalars(select(Task.model).where(Task.id == task_id)).one()

    def get_run_input(self, run_id: str) -> RunInput | None:
        with self._session() as session:
            task = session.scalars(
                select(Task).join(Run, Run.task_id == Task.id).where(Run.id == run_id)
            ).first()
        return _run_input(run_id, task) if task else None

    def list_runs(
        self,
        task_id: str,
        limit: int,
        offset: int = 0,
        status: RunStatus | None = None,
        order: str = "desc",
    ) -> dict:
        """Returns a page of runs and the total. Filter by status; sort by start date."""
        query = select(
            Run.id, Run.status, Run.result, Run.started_at, Run.finished_at
        ).where(Run.task_id == task_id)
        if status is not None:
            query = query.where(Run.status == status)
        columns = (Run.started_at, rowid(Run))
        sort = [c.asc() if order == "asc" else c.desc() for c in columns]
        page = self._get_page(query, sort, limit, offset)
        for run in page["items"]:
            run["pr_url"] = _find_pr_url(run["result"])
            run["results"] = _find_results(run["result"])
        return page

    def finish_run(self, run_id: str, status: RunStatus, result: str | None):
        """Does nothing if the run has already ended."""
        with self._transaction() as session:
            _end(session, run_id, status, result)

    def list_unfinished_runs(self) -> list[str]:
        """Returns their IDs."""
        with self._session() as session:
            return list(
                session.scalars(
                    select(Run.id)
                    .where(Run.status.in_(UNFINISHED))
                    .order_by(rowid(Run))
                )
            )

    def end_interrupted_runs(self, reason: str):
        """Marks running runs as failed and cancelling ones as cancelled. Only for the
        worker, which does one run at a time. Delete their sandboxes first."""
        with self._transaction() as session:
            runs = session.execute(
                select(Run.id, Run.status).where(Run.status.in_(UNFINISHED))
            ).all()
            for run_id, status in runs:
                if status == RunStatus.CANCELLING:
                    _end(session, run_id, RunStatus.CANCELLED, None)
                else:
                    _end(session, run_id, RunStatus.FAILED, reason)

    def is_cancelling(self, run_id: str) -> bool:
        with self._session() as session:
            found = session.scalar(
                select(Run.id).where(
                    Run.id == run_id, Run.status == RunStatus.CANCELLING
                )
            )
        return found is not None

    def add_log(self, run_id: str, log: dict):
        with self._session() as session:
            _add_log(session, run_id, log)

    def get_logs(self, run_id: str, after: int = 0) -> list[dict]:
        """Returns the logs whose `seq` is greater than `after`, oldest first."""
        with self._session() as session:
            logs = session.scalars(
                select(Log).where(Log.run_id == run_id, Log.id > after).order_by(Log.id)
            ).all()
        return [log.log | {"seq": log.id} for log in logs]


def _set_next_run(task: Task):
    """Called when a run starts and ends. Both set it to a future time, so missed
    ones run once, and ones due during a run of the same task are skipped."""
    task.next_run_at = None
    if task.schedule:
        assert task.timezone, "A schedule has a timezone"
        task.next_run_at = to_text(next_run(task.schedule, task.timezone))
    task.updated_at = now()


def _end(session: Session, run_id: str, status: RunStatus, result: str | None):
    task_id = session.scalar(
        update(Run)
        .where(Run.id == run_id, Run.status.in_(UNFINISHED))
        .values(status=status, result=result, finished_at=now())
        .returning(Run.task_id),
        execution_options={"synchronize_session": False},
    )
    if task_id is None:
        return
    if status == RunStatus.FAILED:
        _add_log(session, run_id, {"type": "error", "content": result})
    elif status == RunStatus.CANCELLED:
        _add_log(
            session, run_id, {"type": "cancelled", "content": "Cancelled by the user"}
        )
    task = session.get(Task, task_id)
    assert task
    _set_next_run(task)


def _add_log(session: Session, run_id: str, log: dict):
    session.add(Log(run_id=run_id, log=redact_log(log) | {"created_at": now()}))


_PR_URL = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+")


def _find_pr_url(result: str | None) -> str | None:
    """The pull request the agent reported, if any. Other receipt data (branch, changed
    files, checks) isn't captured yet, so the UI marks it 'Not reported'."""
    if not result:
        return None
    match = _PR_URL.search(result)
    return match.group(0) if match else None


_RESULTS_BLOCK = re.compile(r"```results\s*\n(.*?)```", re.DOTALL)


def _find_results(result: str | None) -> list[dict]:
    """The generic outcomes the agent reported in a ```results block. Each has a title and
    value. Returns [] when absent or malformed, so the UI falls back to the plain text."""
    if not result:
        return []
    match = _RESULTS_BLOCK.search(result)
    if not match:
        return []
    try:
        data = json.loads(match.group(1))
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    return [
        {"title": str(item["title"]), "value": str(item["value"])}
        for item in data
        if isinstance(item, dict) and "title" in item and "value" in item
    ]
