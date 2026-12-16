"""The agent's tools to find the workspace's tasks, their runs and logs. They only read,
so a task run and a chat both get them. Results can be out of date."""

from .dto import RunStatus, TaskStatus
from .run_context import elapsed, to_json
from .service import TaskService

DEFAULT_MAX_TASKS = 20
MAX_TASKS = 50
DEFAULT_MAX_RUNS = 20
MAX_RUNS = 50
DEFAULT_MAX_LOGS = 50
MAX_LOGS = 100


def clamp(value: int, default: int, configured_max: int, hard_max: int) -> int:
    most = configured_max if 0 < configured_max <= hard_max else hard_max
    return default if value <= 0 else min(value, most)


class TaskDiscoveryTools:
    def __init__(
        self,
        task_service: TaskService,
        max_tasks: int = 0,
        max_runs: int = 0,
        max_log_lines: int = 0,
    ):
        self._tasks = task_service
        self._max_tasks = max_tasks
        self._max_runs = max_runs
        self._max_log_lines = max_log_lines

    def list_tasks(
        self,
        search: str = "",
        status: str = "",
        scheduled: bool | None = None,
        limit: int = 0,
        offset: int = 0,
    ) -> str:
        limit = clamp(limit, DEFAULT_MAX_TASKS, self._max_tasks, MAX_TASKS)
        offset = max(offset, 0)
        statuses = None
        if status:
            if status not in set(TaskStatus):
                raise ValueError(f'there\'s no task status called "{status}"')
            statuses = [TaskStatus(status)]
        page = self._tasks.list_tasks(limit, offset, search, statuses, scheduled)
        if not page["items"]:
            return "No tasks found."
        lines = []
        for task in page["items"]:
            repo = ", ".join(task.repos) if task.repos else (task.repo or "")
            schedule = "one-time"
            if task.schedule:
                schedule = f"schedule: {task.schedule}"
                if task.timezone:
                    schedule += f" ({task.timezone})"
                if task.disabled:
                    schedule += ", disabled"
            lines.append(
                f"- {task.id or ''} | {task.title or '(no title)'} |"
                f" status={task.status or ''} | {schedule} | repos={repo}"
            )
        return (
            f"Tasks ({len(page['items'])} of {page['total']} total, offset {offset}):\n"
            + "\n".join(lines)
        )

    def get_task(self, task_id: str) -> str:
        return to_json(self._tasks.get_task(task_id).to_json())

    def list_task_runs(
        self,
        task_id: str,
        limit: int = 0,
        offset: int = 0,
        status: str = "",
        order: str = "",
    ) -> str:
        limit = clamp(limit, DEFAULT_MAX_RUNS, self._max_runs, MAX_RUNS)
        offset = max(offset, 0)
        order = order or "desc"
        if order not in ("asc", "desc"):
            raise ValueError("order must be asc or desc")
        run_status = None
        if status:
            if status not in set(RunStatus):
                raise ValueError(f'there\'s no run status called "{status}"')
            run_status = RunStatus(status)
        page = self._tasks.list_runs(task_id, limit, offset, run_status, order)
        if not page["items"]:
            return f"No runs found for task {task_id}."
        lines = []
        for run in page["items"]:
            line = (
                f"- {run.id} | {run.status} | started {run.started_at} | took"
                f" {elapsed(run.started_at, run.finished_at)}"
            )
            if run.pr_url:
                line += f" | pr={run.pr_url}"
            lines.append(line)
        return (
            f"Runs for task {task_id} ({len(page['items'])} of {page['total']} total,"
            f" offset {offset}, order {order}):\n" + "\n".join(lines)
        )

    def get_task_run(self, run_id: str) -> str:
        run = self._tasks.get_run_row(run_id)
        if run is None:
            raise ValueError(f'there\'s no run with the ID "{run_id}"')
        detail = {
            "run_id": run["id"],
            "task_id": run["task_id"],
            "status": run["status"],
            "started_at": run["started_at"],
            "elapsed": elapsed(run["started_at"], run["finished_at"]),
            "input_tokens": run["input_tokens"],
            "output_tokens": run["output_tokens"],
        }
        for key in ("model", "finished_at", "result"):
            if run[key] is not None:
                detail[key] = run[key]
        return to_json(detail)

    def search_task_run_logs(
        self, run_id: str, text: str, limit: int = 0, offset: int = 0
    ) -> str:
        limit = clamp(limit, DEFAULT_MAX_LOGS, self._max_log_lines, MAX_LOGS)
        offset = max(offset, 0)
        text = text.strip()
        if not text:
            raise ValueError("give the text to search for")
        page = self._tasks.search_run_logs(run_id, text, limit, offset)
        return to_json(
            {
                "run": page["run"],
                "logs": page["items"],
                "total": page["total"],
                "limit": limit,
                "offset": offset,
                "matched": len(page["items"]),
                "query": text,
            }
        )

    def get_task_run_logs(
        self, run_id: str, limit: int = 0, offset: int = 0, order: str = ""
    ) -> str:
        limit = clamp(limit, DEFAULT_MAX_LOGS, self._max_log_lines, MAX_LOGS)
        offset = max(offset, 0)
        order = order or "asc"
        if order not in ("asc", "desc"):
            raise ValueError("order must be asc or desc")
        page = self._tasks.get_run_logs(run_id, limit, offset, order)
        return to_json(
            {
                "run": page["run"],
                "logs": page["items"],
                "total": page["total"],
                "limit": limit,
                "offset": offset,
                "order": order,
            }
        )
