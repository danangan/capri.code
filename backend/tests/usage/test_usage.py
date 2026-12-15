"""Ported from backend-go's usage/service_test.go and api/router/usage_test.go."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from capri.core.api.router import create_usage_router
from capri.core.api.router.common import ValidationFailed, validation
from capri.core.db.cache_store import CacheStore
from capri.core.usage import DAYS_7, DAYS_14, DAYS_30, UsageService, UsageStore

NOW = datetime(2026, 12, 10, 18, 30, tzinfo=UTC)


def at(day: datetime, hour: int) -> str:
    """As the app saves a time on that day in UTC."""
    return f"{day:%Y-%m-%d}T{hour:02d}:00:00.000000+00:00"


def add_run(store: UsageStore, run_id: str, started_at: str, tokens: tuple[int, int]):
    with store._session() as session:
        session.execute(
            text(
                "INSERT INTO runs"
                " (id, task_id, status, started_at, input_tokens, output_tokens)"
                " VALUES (:id, 't1', 'success', :at, :input, :output)"
            ),
            {"id": run_id, "at": started_at, "input": tokens[0], "output": tokens[1]},
        )


@pytest.fixture
def path(tmp_path):
    return tmp_path / "usage.db"


@pytest.fixture
def store(path):
    """With a run and a chat today, a run yesterday and one 10 days ago."""
    store = UsageStore(path)
    add_run(store, "r1", at(NOW, 9), (100, 10))
    with store._session() as session:
        session.execute(
            text(
                "INSERT INTO chats"
                " (id, title, model, created_at, updated_at, input_tokens,"
                " output_tokens) VALUES ('c1', 'chat', 'm', :at, :at, 50, 5)"
            ),
            {"at": at(NOW, 10)},
        )
    add_run(store, "r2", at(NOW - timedelta(days=1), 23), (200, 20))
    add_run(store, "r3", at(NOW - timedelta(days=10), 12), (1000, 100))
    return store


@pytest.fixture
def service(store):
    return UsageService(store, now=lambda: NOW)


TOTAL = 1100 + 110 + 55 + 220


def test_the_days_without_use_are_filled_and_the_tokens_summed(service):
    usage = service.get(DAYS_7)
    assert [day.date for day in usage.days][::6] == ["2026-12-04", "2026-12-10"]
    today, yesterday, empty = usage.days[6], usage.days[5], usage.days[0]
    assert (today.input_tokens, today.output_tokens) == (150, 15)
    assert (today.task_tokens, today.chat_tokens) == (110, 55)
    assert (
        today.task_input_tokens,
        today.task_output_tokens,
        today.chat_input_tokens,
        today.chat_output_tokens,
    ) == (100, 10, 50, 5)
    assert (yesterday.input_tokens, yesterday.output_tokens) == (200, 20)
    assert empty.total_tokens == 0
    assert usage.total_tokens == TOTAL


def test_a_month_includes_older_use(service):
    usage = service.get(DAYS_30)
    assert sum(day.total_tokens for day in usage.days) == TOTAL
    assert usage.total_tokens == TOTAL


def test_a_range_is_cached_for_an_hour(store, path):
    clock = {"now": NOW}
    cache = CacheStore(path)
    cache.now = lambda: clock["now"]
    service = UsageService(store, cache=cache, now=lambda: clock["now"])
    first = service.get(DAYS_7)
    add_run(store, "r-late", at(NOW, 20), (400, 40))
    assert service.get(DAYS_7).total_tokens == first.total_tokens
    clock["now"] = NOW + timedelta(hours=2)
    assert service.get(DAYS_7).total_tokens == first.total_tokens + 440


@pytest.fixture
def client(path):
    app = FastAPI()
    app.add_exception_handler(ValidationFailed, lambda _request, e: validation(str(e)))
    now = datetime(2026, 12, 10, 9, tzinfo=UTC)
    app.include_router(
        create_usage_router(UsageService(UsageStore(path), now=lambda: now))
    )
    return TestClient(app)


def test_the_route_defaults_to_seven_days(client):
    days = client.get("/usage").json()["days"]
    assert len(days) == DAYS_7 and days[-1]["date"] == "2026-12-10"


def test_the_route_takes_days_up_to_a_month(client):
    assert len(client.get("/usage?days=14").json()["days"]) == DAYS_14
    for days in ("0", "31", "week"):
        response = client.get(f"/usage?days={days}")
        assert response.status_code == 422
        assert response.json() == {"detail": [{"msg": "days must be between 1 and 30"}]}
