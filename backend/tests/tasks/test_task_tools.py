"""Ported from backend-go's task_tools_test.go and task_discovery_test.go."""

import json
from dataclasses import replace

import pytest

from capri.core.tasks.dto import (
    DEFAULT_TIMEOUT_MINUTES,
    MAX_TIMEOUT_MINUTES,
    RunStatus,
    TaskDTO,
    TaskStatus,
)
from capri.core.tasks.run_store import RunStore
from capri.core.tasks.service import RunNotFoundError, TaskNotFoundError, TaskService
from capri.core.tasks.task_discovery import TaskDiscoveryTools
from capri.core.tasks.task_fields import TaskChange, TaskFields
from capri.core.tasks.task_store import TaskStore
from capri.core.tasks.task_tools import TaskTools

FIELDS = TaskFields(
    instruction="Bump the dependencies", model="gpt-5", repos=["owner/repo"]
)


@pytest.fixture
def service(tmp_path):
    path = tmp_path / "tasks.db"
    return TaskService(TaskStore(path), RunStore(path))


@pytest.fixture
def tools(service):
    return TaskTools(service)


def create(tools, **change) -> str:
    return json.loads(tools.create(replace(FIELDS, **change)))["id"]


def test_create_saves_a_validated_task(tools, service):
    created = json.loads(tools.create(replace(FIELDS, title="Dependencies")))
    assert created["title"] == "Dependencies"
    task = service.get_task(created["id"])
    assert (task.instruction, task.repos, task.model) == (
        "Bump the dependencies",
        ["owner/repo"],
        "gpt-5",
    )
    assert task.timeout_minutes == DEFAULT_TIMEOUT_MINUTES


@pytest.mark.parametrize(
    "change, message",
    [
        ({"instruction": "  "}, "instruction must not be empty"),
        ({"model": ""}, "model must not be empty"),
        ({"title": "a" * 81}, "title must be between 1 and 80 characters"),
        ({"title": " "}, "title must be between 1 and 80 characters"),
        ({"repos": ["repo"]}, "repo must be owner/name"),
        ({"system_prompt": " "}, "system_prompt must be between 1 and 20000"),
        ({"timeout_minutes": 0}, "timeout_minutes must be between 1 and 720"),
        (
            {"timeout_minutes": MAX_TIMEOUT_MINUTES + 1},
            "timeout_minutes must be between 1 and 720",
        ),
        (
            {"schedule": "0 9 * * 1", "timezone": "Mars/Olympus"},
            "timezone must be a known time zone",
        ),
        ({"schedule": "every monday"}, "5-field cron schedule"),
    ],
)
def test_create_refuses_what_the_api_refuses(tools, service, change, message):
    with pytest.raises(ValueError, match=message):
        tools.create(replace(FIELDS, **change))
    assert service.list_tasks(10, 0)["total"] == 0


def test_create_makes_a_scheduled_task(tools, service):
    task_id = create(tools, schedule="0 9 * * 1", timezone="Europe/Berlin")
    task = service.get_task(task_id)
    assert (task.schedule, task.timezone) == ("0 9 * * 1", "Europe/Berlin")
    assert task.status == TaskStatus.SCHEDULED


def test_edit_changes_only_the_fields_it_sets(tools, service):
    task_id = create(
        tools, title="Before", system_prompt="Be terse", timeout_minutes=30
    )
    instruction = "Bump the major dependencies"
    edited = json.loads(tools.edit(task_id, TaskChange(instruction=instruction)))
    assert edited["instruction"] == instruction
    assert (edited["title"], edited["system_prompt"]) == ("Before", "Be terse")
    assert edited["timeout_minutes"] == 30
    assert (edited["model"], edited["repos"]) == ("gpt-5", ["owner/repo"])
    saved = service.get_task(task_id)
    assert (saved.instruction, saved.title) == (instruction, "Before")


def test_edit_refuses_an_invalid_field_and_keeps_the_task(tools, service):
    task_id = create(tools)
    for change in (TaskChange(model=""), TaskChange(schedule="sometimes")):
        with pytest.raises(ValueError):
            tools.edit(task_id, change)
    task = service.get_task(task_id)
    assert (task.model, task.schedule, task.instruction) == (
        "gpt-5",
        None,
        "Bump the dependencies",
    )


def test_edit_refuses_an_unknown_task(tools):
    with pytest.raises(TaskNotFoundError):
        tools.edit("not-a-task", TaskChange(instruction="anything"))


def test_edit_turns_a_schedule_off(tools, service):
    task_id = create(tools, schedule="0 9 * * 1")
    tools.edit(task_id, TaskChange(schedule=""))
    task = service.get_task(task_id)
    assert (task.schedule, task.timezone) == (None, None)


def test_tools_change_neither_the_status_nor_the_pin(tools, service):
    task_id = create(tools)
    service.set_pinned(task_id, True)
    before = service.get_task(task_id)
    tools.edit(task_id, TaskChange(instruction="Something else"))
    after = service.get_task(task_id)
    assert after.pinned
    assert (after.status, after.disabled) == (before.status, before.disabled)


@pytest.fixture
def discovery(service):
    return TaskDiscoveryTools(service)


@pytest.fixture
def task_ids(service):
    return [
        service.create_task(TaskDTO(instruction=instruction, title=title))
        for instruction, title in (("first task", "Alpha"), ("second task", "Beta"))
    ]


def test_discovery_lists_tasks(discovery, task_ids):
    listed = discovery.list_tasks()
    assert all(text in listed for text in [*task_ids, "Alpha", "Beta"])


def test_discovery_reads_a_task_its_runs_and_logs(discovery, service, task_ids):
    task_id = task_ids[0]
    got = discovery.get_task(task_id)
    assert "first task" in got and task_id in got

    run_id = RunStore(service._run_store._path).create_run(task_id)
    service.add_log(run_id, {"type": "system", "content": "hello"})
    service.finish_run(run_id, RunStatus.SUCCESS, "done")

    runs = discovery.list_task_runs(task_id)
    assert run_id in runs and "success" in runs
    run = discovery.get_task_run(run_id)
    assert "done" in run and task_id in run
    logs = discovery.get_task_run_logs(run_id, 0, 0, "asc")
    assert "hello" in logs and run_id in logs


def test_discovery_says_when_a_run_is_missing(discovery):
    with pytest.raises((ValueError, RunNotFoundError)):
        discovery.get_task_run("nope")
    with pytest.raises((ValueError, RunNotFoundError)):
        discovery.get_task_run_logs("nope", 0, 0, "asc")


def test_discovery_searches_a_runs_logs(discovery, service, task_ids):
    run_id = RunStore(service._run_store._path).create_run(task_ids[0])
    for content in ("first error", "second ok", "third ERROR"):
        service.add_log(run_id, {"type": "system", "content": content})

    found = discovery.search_task_run_logs(run_id, "error", 10, 0)
    assert "first error" in found and "third ERROR" in found
    assert "second ok" not in found
    assert '"total":2' in found and '"query":"error"' in found
    assert '"total":0' in discovery.search_task_run_logs(run_id, "missing", 10, 0)
    with pytest.raises((ValueError, RunNotFoundError)):
        discovery.search_task_run_logs(run_id, "", 10, 0)
    with pytest.raises((ValueError, RunNotFoundError)):
        discovery.search_task_run_logs("nope", "x", 10, 0)
