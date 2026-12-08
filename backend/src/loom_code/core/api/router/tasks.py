from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import (
    AfterValidator,
    BaseModel,
    Field,
    StringConstraints,
    model_validator,
)

from ...tasks.dto import (
    DEFAULT_TIMEOUT_MINUTES,
    MAX_TIMEOUT_MINUTES,
    RunStatus,
    TaskFields,
    TaskStatus,
)
from ...tasks.schedule import check_cron, check_timezone
from ...tasks.service import TaskConflictError, TaskNotFoundError, TaskService
from .git import RepoName

CronSchedule = Annotated[str, AfterValidator(check_cron)]
Timezone = Annotated[str, AfterValidator(check_timezone)]


class Task(BaseModel):
    title: (
        Annotated[
            str,
            StringConstraints(strip_whitespace=True, min_length=1, max_length=80),
        ]
        | None
    ) = Field(default=None, description="Only for the user. The agent doesn't get it.")
    instruction: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    repos: list[RepoName] = Field(
        default_factory=list, description="The repositories to work on"
    )
    system_prompt: (
        Annotated[
            str,
            StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000),
        ]
        | None
    ) = Field(
        default=None,
        description="Replaces the default, which is to open a pull request",
    )
    model: str | None = Field(
        default=None,
        min_length=1,
        description="Defaults to the first model the LLM server lists",
    )
    timeout_minutes: int = Field(
        default=DEFAULT_TIMEOUT_MINUTES,
        ge=1,
        le=MAX_TIMEOUT_MINUTES,
        description="A run that takes longer is stopped and fails",
    )
    schedule: CronSchedule | None = Field(
        default=None,
        description="Cron schedule, at most hourly. Runs once, right away, if omitted",
    )
    timezone: Timezone = Field(
        default="UTC", description="IANA time zone of the schedule"
    )
    disabled: bool | None = Field(
        default=None,
        description="Stops a scheduled task's runs. Omit to keep it as it is, which is"
        " enabled for a new task",
    )

    @model_validator(mode="after")
    def _only_schedules_are_disabled(self):
        if self.disabled and self.schedule is None:
            raise ValueError("only a scheduled task can be disabled")
        return self

    def to_dto(self) -> TaskFields:
        return TaskFields(**self.model_dump())


class BulkDeleteTask(BaseModel):
    ids: Annotated[list[str], Field(min_length=1, max_length=100)]


class BulkDeleteTaskResult(BaseModel):
    kept: list[str] = Field(description="The ones that are running")


@contextmanager
def _http_errors() -> Iterator[None]:
    try:
        yield
    except TaskNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND) from None
    except TaskConflictError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None


def create_task_router(task_service: TaskService) -> APIRouter:
    router = APIRouter()

    # The client polls GET /tasks/{id}
    @router.post("/tasks", status_code=status.HTTP_202_ACCEPTED)
    def create_task(task: Task):
        return {"id": task_service.create_task(task.to_dto())}

    @router.get("/tasks")
    def list_tasks(
        limit: int = Query(10, ge=1, le=100),
        offset: int = Query(0, ge=0),
        search: str = Query("", max_length=200),
        task_status: Annotated[TaskStatus | None, Query(alias="status")] = None,
        scheduled: bool | None = None,
    ):
        return task_service.list_tasks(limit, offset, search, task_status, scheduled)

    @router.get("/tasks/{task_id}")
    def get_task(task_id: str):
        with _http_errors():
            return task_service.get_task(task_id)

    @router.patch("/tasks/{task_id}")
    def update_task(task_id: str, task: Task):
        with _http_errors():
            return task_service.update_task(task_id, task.to_dto())

    @router.get("/tasks/{task_id}/runs")
    def list_runs(
        task_id: str,
        limit: int = Query(10, ge=1, le=100),
        offset: int = Query(0, ge=0),
        run_status: Annotated[RunStatus | None, Query(alias="status")] = None,
        order: str = Query("desc", pattern="^(asc|desc)$"),
    ):
        with _http_errors():
            return task_service.list_runs(task_id, limit, offset, run_status, order)

    @router.get("/runs/{run_id}/logs")
    def get_run_logs(
        run_id: str,
        after: int = Query(0, ge=0, description="Only return logs after this `seq`"),
    ):
        with _http_errors():
            return task_service.get_run_logs(run_id, after)

    @router.post("/tasks/{task_id}/retry", status_code=status.HTTP_202_ACCEPTED)
    def retry_task(task_id: str):
        with _http_errors():
            task_service.retry_task(task_id)

    @router.post("/tasks/{task_id}/cancel", status_code=status.HTTP_202_ACCEPTED)
    def cancel_task(task_id: str):
        with _http_errors():
            task_service.cancel_task(task_id)

    @router.post("/tasks/{task_id}/disable", status_code=status.HTTP_202_ACCEPTED)
    def disable_task(task_id: str):
        with _http_errors():
            task_service.disable_task(task_id)

    @router.post("/tasks/{task_id}/enable", status_code=status.HTTP_202_ACCEPTED)
    def enable_task(task_id: str):
        with _http_errors():
            task_service.enable_task(task_id)

    @router.post("/tasks/bulk-delete")
    def delete_tasks(request: BulkDeleteTask) -> BulkDeleteTaskResult:
        return BulkDeleteTaskResult(kept=task_service.delete_tasks(request.ids))

    @router.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_task(task_id: str):
        with _http_errors():
            task_service.delete_task(task_id)

    return router
