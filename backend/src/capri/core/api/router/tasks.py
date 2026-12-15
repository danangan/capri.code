from collections.abc import Callable, Generator
from contextlib import contextmanager

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel

from ...tasks.dto import RunStatus, TaskDTO, TaskStatus
from ...tasks.service import (
    RunNotFoundError,
    TaskConflictError,
    TaskNotFoundError,
    TaskService,
)
from ...tasks.task_fields import TaskFields, TaskValidationError, validate_task
from .common import ValidationFailed, pagination, query_bool

# The ones a run can be listed by
RUN_STATUSES = {s.value for s in RunStatus} - {RunStatus.PENDING.value}


class TaskBody(BaseModel):
    """A task as POST /tasks and PATCH /tasks/{task_id} take it."""

    title: str | None = None
    instruction: str = ""
    repos: list[str] | None = None
    repo: str | None = None
    system_prompt: str | None = None
    model: str = ""
    timeout_minutes: int | None = None
    schedule: str | None = None
    timezone: str | None = None
    disabled: bool | None = None

    def validate_task(self, current: str | None = None) -> TaskDTO:
        try:
            return validate_task(TaskFields(**self.model_dump()), current)
        except TaskValidationError as e:
            raise ValidationFailed(str(e)) from None


class BulkDeleteTask(BaseModel):
    ids: list[str] = []


def task_json(task: TaskDTO) -> dict:
    """A task as GET /tasks/{task_id} returns it. Its tokens are at /tokens."""
    return task.to_json() | {"input_tokens": 0, "output_tokens": 0}


@contextmanager
def _http_errors() -> Generator[None]:
    try:
        yield
    except TaskNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found") from None
    except RunNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Run not found") from None
    except TaskConflictError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None


def _order(request: Request, default: str) -> str:
    order = request.query_params.get("order") or default
    if order not in ("asc", "desc"):
        raise ValidationFailed("order must be asc or desc")
    return order


def _search(request: Request) -> str:
    search = request.query_params.get("search", "")
    # In bytes, as backend-go counts them
    if len(search.encode()) > 200:
        raise ValidationFailed("search must be at most 200 characters")
    return search


def _action(run: Callable[[str], None]) -> Callable[[str], None]:
    def act(task_id: str):
        with _http_errors():
            run(task_id)

    return act


def create_task_router(task_service: TaskService) -> APIRouter:
    router = APIRouter()

    # The client polls GET /tasks/{id}
    @router.post("/tasks", status_code=status.HTTP_202_ACCEPTED)
    def create_task(body: TaskBody):
        return {"id": task_service.create_task(body.validate_task())}

    @router.get("/tasks")
    def list_tasks(request: Request):
        limit, offset = pagination(request)
        search = _search(request)
        statuses = None
        if raw := request.query_params.get("status"):
            if raw not in set(TaskStatus):
                raise ValidationFailed("status is not a task status")
            statuses = [TaskStatus(raw)]
        page = task_service.list_tasks(
            limit,
            offset,
            search.strip(),
            statuses,
            query_bool(request, "scheduled"),
            query_bool(request, "pinned"),
        )
        return {
            "items": [task.to_json() for task in page["items"]],
            "total": page["total"],
        }

    @router.get("/tasks/{task_id}")
    def get_task(task_id: str):
        with _http_errors():
            return task_json(task_service.get_task(task_id))

    @router.get("/tasks/{task_id}/tokens")
    def get_task_tokens(task_id: str):
        with _http_errors():
            return task_service.get_task_tokens(task_id)

    @router.patch("/tasks/{task_id}")
    def update_task(task_id: str, body: TaskBody):
        with _http_errors():
            existing = task_service.get_task(task_id)
            task = body.validate_task(existing.schedule)
            return task_json(task_service.update_task(task_id, task))

    @router.post("/tasks/{task_id}/pin")
    def pin_task(task_id: str):
        with _http_errors():
            return task_json(task_service.set_pinned(task_id, True))

    @router.post("/tasks/{task_id}/unpin")
    def unpin_task(task_id: str):
        with _http_errors():
            return task_json(task_service.set_pinned(task_id, False))

    @router.get("/tasks/{task_id}/runs")
    def list_runs(task_id: str, request: Request):
        limit, offset = pagination(request)
        run_status = None
        if raw := request.query_params.get("status"):
            if raw not in RUN_STATUSES:
                raise ValidationFailed("status is not a run status")
            run_status = RunStatus(raw)
        order = _order(request, "desc")
        with _http_errors():
            page = task_service.list_runs(task_id, limit, offset, run_status, order)
        return {
            "items": [run.to_json() for run in page["items"]],
            "total": page["total"],
        }

    @router.get("/runs/{run_id}")
    def get_run(run_id: str):
        with _http_errors():
            return task_service.get_run_detail(run_id)

    @router.get("/runs/{run_id}/logs")
    def get_run_logs(run_id: str, request: Request):
        limit, offset = pagination(request)
        order = _order(request, "asc")
        search = _search(request)
        with _http_errors():
            page = task_service.get_run_logs(run_id, limit, offset, order, search)
        return page | {"run": page["run"].to_json()}

    @router.get("/runs/{run_id}/logs/latest")
    def get_latest_run_log(run_id: str):
        with _http_errors():
            return task_service.get_latest_run_log(run_id)

    actions = {
        "retry": task_service.retry_task,
        "cancel": task_service.cancel_task,
        "disable": task_service.disable_task,
        "enable": task_service.enable_task,
    }
    for action, run in actions.items():
        router.add_api_route(
            f"/tasks/{{task_id}}/{action}",
            _action(run),
            methods=["POST"],
            status_code=status.HTTP_202_ACCEPTED,
            name=f"{action}_task",
        )

    @router.post("/tasks/bulk-delete")
    def delete_tasks(body: BulkDeleteTask):
        if not 1 <= len(body.ids) <= 100:
            raise ValidationFailed("ids must have between 1 and 100 items")
        return {"kept": task_service.delete_tasks(body.ids)}

    @router.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_task(task_id: str):
        with _http_errors():
            task_service.delete_task(task_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return router
