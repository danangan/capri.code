"""Ported from backend-go's usage_test.go."""

from datetime import UTC, datetime, timedelta

import pytest

from capri.core.db.cache_store import CacheStore
from capri.core.db.engine import connect
from capri.core.tasks.dto import RunStatus, TaskDTO
from capri.core.tasks.run_store import RunStore
from capri.core.tasks.service import TaskNotFoundError, TaskService
from capri.core.tasks.task_store import TaskStore

NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)


@pytest.fixture
def path(tmp_path):
    return tmp_path / "tasks.db"


class Clock:
    def __init__(self):
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def service(path):
    return TaskService(TaskStore(path), RunStore(path), context_window=lambda _: 32768)


@pytest.fixture
def cached(path, clock):
    """A service whose token totals are cached, at the clock's time."""
    cache = CacheStore(path)
    cache.now = clock
    return TaskService(TaskStore(path), RunStore(path), cache=cache, cache_now=clock)


def tokens(service, task_id) -> tuple[int, int]:
    totals = service.get_task_tokens(task_id)
    return totals.input_tokens, totals.output_tokens


def set_input_tokens(path, run_id, input_tokens, output_tokens=None):
    """Behind the service, as no run's writer does."""
    with connect(path) as conn:
        conn.execute(
            "UPDATE runs SET input_tokens = ?,"
            " output_tokens = coalesce(?, output_tokens) WHERE id = ?",
            (input_tokens, output_tokens, run_id),
        )


def test_run_usage_adds_up_and_the_task_sums_its_runs(service):
    task_id = service.create_task(TaskDTO(instruction="Do it", model="m"))
    run = service.start_next_run()
    # Two steps, then a failed call that reports no context
    for usage in ((100, 10, 110), (200, 20, 330), (5, 0, 0)):
        service.add_usage(run.id, *usage)
    [got] = service.list_runs(task_id, 10, 0, None, "desc")["items"]
    assert (got.input_tokens, got.output_tokens, got.context_tokens) == (305, 30, 330)
    assert got.context_window == 32768
    assert tokens(service, task_id) == (305, 30)


def test_task_tokens_are_cached_for_an_hour(cached, path, clock):
    task_id = cached.create_task(TaskDTO(instruction="Do it"))
    run_id = RunStore(path).create_run(task_id)
    set_input_tokens(path, run_id, 10, 1)
    assert tokens(cached, task_id) == (10, 1)

    set_input_tokens(path, run_id, 999, 99)
    assert tokens(cached, task_id) == (10, 1)
    clock.now = NOW + timedelta(hours=2)
    assert tokens(cached, task_id) == (999, 99)


def test_task_tokens_catch_up_when_a_run_ends(cached, path, clock):
    """The totals are cached, but a run's tokens reach them as soon as it records
    them, rather than when the cache's hour is up."""
    task_id = cached.create_task(TaskDTO(instruction="Do it"))
    # The page opens before the first run, so 0 is cached
    assert tokens(cached, task_id) == (0, 0)

    run = cached.start_next_run()
    cached.add_usage(run.id, 1200, 300, 1500)
    cached.finish_run(run.id, RunStatus.SUCCESS, None)
    # The page's 15-second poll and its reload
    for later in (timedelta(seconds=15), timedelta(minutes=1), timedelta(minutes=59)):
        clock.now = NOW + later
        assert tokens(cached, task_id) == (1200, 300)

    cached.retry_task(task_id)
    run = cached.start_next_run()
    cached.add_usage(run.id, 800, 200, 1000)
    assert tokens(cached, task_id) == (2000, 500)
    cached.finish_run(run.id, RunStatus.SUCCESS, None)
    assert tokens(cached, task_id) == (2000, 500)

    # Still cached between runs
    set_input_tokens(path, run.id, 9999)
    assert tokens(cached, task_id) == (2000, 500)


def test_tokens_of_an_unknown_task(service):
    with pytest.raises(TaskNotFoundError):
        service.get_task_tokens("missing")


def test_a_run_in_progress_does_not_stop_another_from_starting(service):
    """So the worker can do several runs at once."""
    for _ in range(3):
        service.create_task(TaskDTO(instruction="Do it", model="m"))
    started = {service.start_next_run().id for _ in range(3)}
    assert len(started) == 3
    assert service.start_next_run() is None
