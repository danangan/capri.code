import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from ..db.cache_store import CacheStore
from ..db.orm import to_text
from .dto import DayUsage, Usage
from .store import UsageStore, day_text

CACHE_TTL = timedelta(hours=1)
"""The Usage page polls every 30 seconds, so recomputing hourly is fresh enough."""
CACHE_VERSION = "v3"
"""Changes with Usage's fields, so an update doesn't serve a cached result without
them. Matches backend-go's, which shares the cache."""


class UsageService:
    def __init__(
        self,
        store: UsageStore,
        cache: CacheStore | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self._store = store
        self._cache = cache
        self.now = now

    def get(self, days: int) -> Usage:
        """The last `days`, today included and oldest first, and every token used so
        far. Cached per range for CACHE_TTL, so a recent run may not count yet."""
        if self._cache is not None and (cached := self._cached(days)) is not None:
            return cached
        usage = self._compute(days)
        if self._cache is not None:
            self._cache.set(
                _key(days),
                json.dumps(usage.to_json()),
                to_text(self.now().astimezone(UTC) + CACHE_TTL),
            )
        return usage

    def _compute(self, days: int) -> Usage:
        last = self.now().astimezone(UTC)
        totals = self._store.day_totals(last, days)
        first = last - timedelta(days=days - 1)
        # An empty day is zero, so the chart has no gaps
        dates = (day_text(first + timedelta(days=offset)) for offset in range(days))
        return Usage(
            days=[totals.get(date) or DayUsage(date) for date in dates],
            total_tokens=self._store.total_tokens(),
        )

    def _cached(self, days: int) -> Usage | None:
        assert self._cache is not None
        value = self._cache.get(_key(days))
        if value is None:
            return None
        try:
            return Usage.from_json(json.loads(value))
        except ValueError, TypeError, KeyError:
            return None  # A damaged entry is recomputed


def _key(days: int) -> str:
    return f"usage:{CACHE_VERSION}:days:{days}"
