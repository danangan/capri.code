import json
import re
import uuid
from collections.abc import Iterable

from sqlalchemy import Select, Text, delete, func, select, type_coerce, update

from ..db.orm import now, rowid
from ..db.store import BaseStore, Page, rows_changed
from ..security.redaction import redact_log
from .db_models import Log, Run
from .dto import UNFINISHED, RunResult, RunStatus, RunSummary

SUMMARY_COLUMNS = (
    Run.id,
    Run.model,
    Run.status,
    Run.result,
    Run.started_at,
    Run.finished_at,
    Run.input_tokens,
    Run.output_tokens,
    Run.context_tokens,
)
RUN_COLUMNS = (*SUMMARY_COLUMNS, Run.task_id, Run.interruptions)


class RunStore(BaseStore):
    """Stores runs and their logs. TaskService decides when they start and end, and what
    they log."""

    def create_run(self, task_id: str, model: str | None = None) -> str:
        """Adds a running one, and returns its ID. Raises IntegrityError if the task
        already has an unfinished one."""
        run_id = str(uuid.uuid4())
        with self._session() as session:
            session.add(
                Run(
                    id=run_id,
                    task_id=task_id,
                    model=model,
                    status=RunStatus.RUNNING,
                    started_at=now(),
                )
            )
        return run_id

    def get_run(self, run_id: str) -> dict | None:
        """Without its history."""
        with self._session() as session:
            row = session.execute(select(*RUN_COLUMNS).where(Run.id == run_id)).first()
        return dict(row._mapping) if row else None

    def get_run_summary(self, run_id: str) -> RunSummary | None:
        """As a task's run list shows it."""
        with self._session() as session:
            row = session.execute(
                select(*SUMMARY_COLUMNS).where(Run.id == run_id)
            ).first()
        return _summary(dict(row._mapping)) if row else None

    def list_runs(
        self,
        task_id: str,
        limit: int,
        offset: int = 0,
        status: RunStatus | None = None,
        order: str = "desc",
    ) -> Page[RunSummary]:
        """A page of runs and the total, filtered by status and sorted by start."""
        query = select(*SUMMARY_COLUMNS).where(Run.task_id == task_id)
        if status is not None:
            query = query.where(Run.status == status)
        columns = (Run.started_at, rowid(Run))
        sort = [c.asc() if order == "asc" else c.desc() for c in columns]
        page = self._get_page(query, sort, limit, offset)
        return {
            "items": [_summary(run) for run in page["items"]],
            "total": page["total"],
        }

    def list_earlier_runs(
        self,
        task_id: str,
        current_id: str,
        limit: int,
        status: RunStatus | None = None,
    ) -> list[RunSummary]:
        """The task's runs other than current_id, newest first."""
        query = select(*SUMMARY_COLUMNS).where(
            Run.task_id == task_id, Run.id != current_id
        )
        if status is not None:
            query = query.where(Run.status == status)
        query = query.order_by(Run.started_at.desc(), rowid(Run).desc()).limit(limit)
        with self._session() as session:
            return [_summary(dict(row)) for row in session.execute(query).mappings()]

    def list_unfinished_runs(self) -> list[dict]:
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
        """None if the run doesn't exist or has no history."""
        with self._session() as session:
            return session.scalar(select(Run.history).where(Run.id == run_id)) or None

    def delete_run(self, run_id: str):
        """Also deletes its logs."""
        with self._session() as session:
            rows_changed(session, delete(Log).where(Log.run_id == run_id))
            rows_changed(session, delete(Run).where(Run.id == run_id))

    def add_usage(
        self, run_id: str, input_tokens: int, output_tokens: int, context_tokens: int
    ):
        """Adds model calls' tokens. A context of 0 keeps the saved one."""
        values = {
            "input_tokens": Run.input_tokens + input_tokens,
            "output_tokens": Run.output_tokens + output_tokens,
        }
        if context_tokens > 0:
            values["context_tokens"] = context_tokens
        with self._session() as session:
            rows_changed(session, update(Run).where(Run.id == run_id).values(values))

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

    def get_log_page(
        self,
        run_id: str,
        limit: int,
        offset: int = 0,
        order: str = "asc",
        search: str = "",
    ) -> Page[dict]:
        """A page of the run's logs and their total, oldest first unless order is
        "desc". With a search, only logs whose JSON has that text, ignoring case."""
        query = _logs(run_id, search)
        sort = Log.id.desc() if order == "desc" else Log.id.asc()
        return self._log_page(query, sort, limit, offset)

    def search_logs(
        self, run_id: str, text: str, limit: int, offset: int = 0
    ) -> Page[dict]:
        """Logs whose JSON has the text, ignoring case, oldest first. Empty text
        matches none."""
        if not text.strip():
            return {"items": [], "total": 0}
        return self._log_page(_logs(run_id, text), Log.id.asc(), limit, offset)

    def get_latest_log(self, run_id: str) -> dict | None:
        """The run's newest log. The activity tab polls it instead of the whole log,
        which a long run makes large."""
        with self._session() as session:
            row = session.execute(
                select(Log.id, _raw_log())
                .where(Log.run_id == run_id)
                .order_by(Log.id.desc())
                .limit(1)
            ).first()
        return _to_log(row[0], row[1]) if row else None

    def get_logs(self, run_id: str, after: int = 0) -> list[dict]:
        """The logs whose `seq` is greater than `after`, oldest first."""
        with self._session() as session:
            rows = session.execute(
                select(Log.id, _raw_log())
                .where(Log.run_id == run_id, Log.id > after)
                .order_by(Log.id)
            ).all()
        return [log for row in rows if (log := _to_log(row[0], row[1])) is not None]

    def _log_page(self, query: Select, sort, limit: int, offset: int) -> Page[dict]:
        """Leaves out logs that aren't valid JSON, so a page can be shorter than its
        limit."""
        page = self._get_page(query, [sort], limit, offset)
        items = [_to_log(row["id"], row["log"]) for row in page["items"]]
        return {"items": [i for i in items if i is not None], "total": page["total"]}


def _raw_log():
    """The log's text, which may not be valid JSON."""
    return func.coalesce(type_coerce(Log.log, Text), "").label("log")


def _logs(run_id: str, search: str) -> Select:
    query = select(Log.id, _raw_log()).where(Log.run_id == run_id)
    if text := search.strip():
        text_log = type_coerce(Log.log, Text)
        query = query.where(func.instr(func.lower(text_log), text.lower()) > 0)
    return query


def _to_log(seq: int, text: str) -> dict | None:
    """As the API returns it, with its seq. None if it isn't a JSON object."""
    try:
        log = json.loads(text)
    except ValueError:
        return None
    return log | {"seq": seq} if isinstance(log, dict) else None


def _summary(row: dict) -> RunSummary:
    summary = RunSummary(**{k: row[k] for k in (c.key for c in SUMMARY_COLUMNS)})
    summary.status = RunStatus(summary.status)
    summary.pr_url = find_pr_url(summary.result)
    summary.results = find_results(summary.result)
    return summary


_PR_URL = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+", re.ASCII)


def find_pr_url(result: str | None) -> str | None:
    """The pull request the agent reported, if any."""
    match = _PR_URL.search(result or "")
    return match.group(0) if match else None


_RESULTS_BLOCK = re.compile(r"```results\s*\n(.*?)```", re.DOTALL)


def find_results(result: str | None) -> list[RunResult]:
    """The outcomes the agent reported in a ```results block, each with a title and a
    value. [] when absent or malformed."""
    match = _RESULTS_BLOCK.search(result or "")
    if not match:
        return []
    try:
        data = json.loads(match.group(1))
    except ValueError:
        return []
    if not isinstance(data, list):
        return []
    return [
        RunResult(title=_to_string(item["title"]), value=_to_string(item["value"]))
        for item in data
        if isinstance(item, dict) and "title" in item and "value" in item
    ]


def _to_string(value: object) -> str:
    """A string as it is, and anything else as JSON, as backend-go writes it."""
    if isinstance(value, str):
        return value
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)
