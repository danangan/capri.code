import json
import re
import uuid
from collections.abc import Iterable

from sqlalchemy import delete, select, update

from ..db.orm import now, rowid
from ..db.store import BaseStore, Page, Row, rows_changed
from ..security.redaction import redact_log
from .db_models import Log, Run
from .dto import UNFINISHED, RunStatus

RUN_COLUMNS = (
    Run.id,
    Run.task_id,
    Run.status,
    Run.result,
    Run.started_at,
    Run.finished_at,
    Run.interruptions,
)


class RunStore(BaseStore):
    """Stores runs and their logs. TaskService decides when they start and end, and what
    they log."""

    def create_run(self, task_id: str) -> str:
        """Adds a running one, and returns its ID. Raises IntegrityError if the task
        already has an unfinished one."""
        run_id = str(uuid.uuid4())
        with self._session() as session:
            session.add(
                Run(
                    id=run_id,
                    task_id=task_id,
                    status=RunStatus.RUNNING,
                    started_at=now(),
                )
            )
        return run_id

    def get_run(self, run_id: str) -> Row | None:
        with self._session() as session:
            row = session.execute(select(*RUN_COLUMNS).where(Run.id == run_id)).first()
        return dict(row._mapping) if row else None

    def list_runs(
        self,
        task_id: str,
        limit: int,
        offset: int = 0,
        status: RunStatus | None = None,
        order: str = "desc",
    ) -> Page[Row]:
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

    def list_unfinished_runs(self) -> list[Row]:
        """Oldest first."""
        with self._session() as session:
            rows = session.execute(
                select(*RUN_COLUMNS)
                .where(Run.status.in_(UNFINISHED))
                .order_by(rowid(Run))
            )
            return [dict(row) for row in rows.mappings()]

    def update_run(
        self,
        run_id: str,
        *,
        status: RunStatus,
        result: str | None,
        finished_at: str | None,
        if_status: Iterable[RunStatus] | None = None,
    ) -> bool:
        """Returns False if it doesn't exist, or its status isn't one of `if_status`."""
        query = update(Run).where(Run.id == run_id)
        if if_status is not None:
            query = query.where(Run.status.in_(if_status))
        with self._session() as session:
            changed = rows_changed(
                session,
                query.values(
                    status=status, result=result, finished_at=finished_at, history=None
                ),
            )
        return changed > 0

    def interrupt_run(self, run_id: str) -> bool:
        """Marks a running one as interrupted. Returns False if it isn't running."""
        with self._session() as session:
            query = (
                update(Run)
                .where(Run.id == run_id, Run.status == RunStatus.RUNNING)
                .values(
                    status=RunStatus.INTERRUPTED, interruptions=Run.interruptions + 1
                )
            )
            return rows_changed(session, query) > 0

    def resume_run(self, run_id: str) -> bool:
        """Marks an interrupted one as running. Returns False if it isn't interrupted."""
        with self._session() as session:
            query = (
                update(Run)
                .where(Run.id == run_id, Run.status == RunStatus.INTERRUPTED)
                .values(status=RunStatus.RUNNING)
            )
            return rows_changed(session, query) > 0

    def save_history(self, run_id: str, history: list[dict]):
        """Only while it's unfinished."""
        with self._session() as session:
            rows_changed(
                session,
                update(Run)
                .where(Run.id == run_id, Run.status.in_(UNFINISHED))
                .values(history=history),
            )

    def get_history(self, run_id: str) -> list[dict] | None:
        with self._session() as session:
            return session.scalar(select(Run.history).where(Run.id == run_id))

    def delete_run(self, run_id: str):
        """Also deletes its logs."""
        with self._session() as session:
            rows_changed(session, delete(Log).where(Log.run_id == run_id))
            rows_changed(session, delete(Run).where(Run.id == run_id))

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
            session.add(Log(run_id=run_id, log=redact_log(log) | {"created_at": now()}))

    def get_logs(self, run_id: str, after: int = 0) -> list[dict]:
        """Returns the logs whose `seq` is greater than `after`, oldest first."""
        with self._session() as session:
            logs = session.scalars(
                select(Log).where(Log.run_id == run_id, Log.id > after).order_by(Log.id)
            ).all()
        return [log.log | {"seq": log.id} for log in logs]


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
