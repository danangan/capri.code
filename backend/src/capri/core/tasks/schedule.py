"""Cron schedules, as backend-go's tasks/schedule.go reads them, so both compute the
same next runs."""

import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_INT = re.compile(r"[+-]?[0-9]+")
_EPOCH = date(1970, 1, 1)
# A schedule can be rare, such as February 29th
_SEARCH_YEARS = 5


def check_cron(cron: str) -> str:
    """Validates the schedule: a 5-field cron with a minute, * or */N minutes, every day
    of the month and every month, and weekdays without a step. Hour steps (0 */3 * * *)
    are accepted for intervals of several hours. So the API only accepts what the task
    form offers: every N minutes or hours, daily, or weekly on chosen days. Returns the
    normalized schedule.

    next_run still runs schedules saved before this, on a day of the month or every N
    weeks (0 9 * * 1/2)."""
    fields = cron.split()
    if (
        len(fields) != 5
        or not _check_minutes(fields[0])
        or fields[2] != "*"
        or fields[3] != "*"
        or "/" in fields[4]
    ):
        raise ValueError(
            "must be a 5-field cron schedule with a minute, * or */N minutes, every day"
            " of the month, every month, and weekdays without a step"
        )
    try:
        _parse(fields)
    except ValueError:
        raise ValueError("not a valid cron schedule") from None
    return " ".join(fields)


def _check_minutes(minutes: str) -> bool:
    """A single minute, every minute, or every Nth minute. A step like */61 would
    otherwise silently run hourly."""
    if minutes == "*":
        return True
    if minutes.startswith("*/"):
        return _is_int(minutes[2:]) and 1 <= int(minutes[2:]) <= 59
    return _is_int(minutes) and 0 <= int(minutes) <= 59


def _is_int(text: str) -> bool:
    """As Go's strconv.Atoi accepts it."""
    return _INT.fullmatch(text) is not None


def _atoi(text: str) -> int:
    if not _is_int(text):
        raise ValueError(f"not a number: {text!r}")
    return int(text)


@dataclass
class _Cron:
    minutes: set[int]
    hours: set[int]
    days: set[int]
    months: set[int]
    weekdays: set[int]
    """0 is Sunday."""
    all_days: bool
    all_weekdays: bool
    weekday_step: int = 1
    """The N in a weekday field like 1/2: every N weeks on that weekday."""
    weekday_base: int = 0
    _anchor: date | None = field(default=None, repr=False)

    def matches(self, day: date) -> bool:
        if day.month not in self.months:
            return False
        weekday = (day.weekday() + 1) % 7
        dom, dow = day.day in self.days, weekday in self.weekdays
        # Standard cron: when both are restricted, either is enough
        if not self.all_days and not self.all_weekdays:
            day_match = dom or dow
        elif not self.all_days:
            day_match = dom
        else:
            day_match = dow
        if not day_match:
            return False
        return self.weekday_step <= 1 or self._in_step(day)

    def _in_step(self, day: date) -> bool:
        """The first such weekday after the Unix epoch starts the cycle, so the choice
        is stable across restarts."""
        if self._anchor is None:
            base = self.weekday_base % 7
            anchor = _EPOCH
            while (anchor.weekday() + 1) % 7 != base:
                anchor += timedelta(days=1)
            self._anchor = anchor
        weeks = (day - self._anchor).days // 7
        return weeks % self.weekday_step == 0


def _parse_field(
    text: str, maximum: int, allow_zero: bool, single_base_step_to_max: bool
) -> set[int]:
    values: set[int] = set()
    minimum = 0 if allow_zero else 1
    for part in text.split(","):
        step = 1
        base = part
        if "/" in part:
            base, after = part.split("/", 1)
            step = _atoi(after)
            if step <= 0:
                raise ValueError("invalid step")
        start, end = minimum, maximum
        if base != "*":
            if "-" in base:
                low, high = base.split("-", 1)
                start, end = _atoi(low), _atoi(high)
            else:
                start = end = _atoi(base)
                # A step with a single base starts there: 1/2 in the hour field is
                # 1,3,5,... Weekday steps are a week cycle, handled separately.
                if step > 1 and single_base_step_to_max:
                    end = maximum
        if start < minimum or end > maximum or start > end:
            raise ValueError("out of range")
        values.update(range(start, end + 1, step))
    if not values:
        raise ValueError("no values")
    return values


def _parse(fields: list[str]) -> _Cron:
    weekdays = _parse_field(fields[4], 7, True, False)
    # Cron's 0 and 7 both mean Sunday
    if 7 in weekdays:
        weekdays = (weekdays - {7}) | {0}
    cron = _Cron(
        minutes=_parse_field(fields[0], 59, True, True),
        hours=_parse_field(fields[1], 23, True, True),
        days=_parse_field(fields[2], 31, False, True),
        months=_parse_field(fields[3], 12, False, True),
        weekdays=weekdays,
        all_days=fields[2].startswith("*"),
        all_weekdays=fields[4].startswith("*"),
    )
    parts = fields[4].split(",")
    if len(parts) == 1 and "/" in parts[0]:
        base, step = parts[0].split("/", 1)
        if _is_int(base) and 0 <= int(base) <= 7 and _is_int(step) and int(step) > 1:
            cron.weekday_step, cron.weekday_base = int(step), int(base)
    return cron


def _zone(timezone: str) -> ZoneInfo:
    try:
        return ZoneInfo(timezone)
    except ZoneInfoNotFoundError, ValueError:
        raise ValueError("not a known time zone") from None


def _exists(local: datetime) -> bool:
    """Whether the wall-clock time exists, which it doesn't in a DST spring-forward
    gap."""
    back = local.astimezone(UTC).astimezone(local.tzinfo)
    return back.replace(tzinfo=None) == local.replace(tzinfo=None, fold=0)


def next_run(cron: str, timezone: str, after: datetime | None = None) -> datetime:
    """The next time the schedule runs, in UTC. The schedule is in the time zone's local
    time, including its DST: a time in a spring-forward gap is skipped, and one that
    repeats at fall-back runs at its first occurrence, or its second if the first has
    passed."""
    fields = cron.split()
    if len(fields) != 5:
        raise ValueError("not a valid cron schedule")
    try:
        schedule = _parse(fields)
    except ValueError:
        raise ValueError("not a valid cron schedule") from None
    zone = _zone(timezone)
    start = (after or datetime.now(UTC)).astimezone(UTC)
    start = start.replace(second=0, microsecond=0) + timedelta(minutes=1)
    day = start.astimezone(zone).date()
    limit = _add_years(day, _SEARCH_YEARS)
    while day < limit:
        if schedule.matches(day):
            for hour in sorted(schedule.hours):
                repeated: datetime | None = None
                for minute in sorted(schedule.minutes):
                    first = datetime(
                        day.year, day.month, day.day, hour, minute, tzinfo=zone
                    )
                    if not _exists(first):
                        continue
                    first_utc = first.astimezone(UTC)
                    if first_utc >= start:
                        return first_utc
                    second_utc = first.replace(fold=1).astimezone(UTC)
                    if second_utc > first_utc and second_utc >= start:
                        repeated = min(repeated or second_utc, second_utc)
                if repeated:
                    return repeated
        day += timedelta(days=1)
    raise ValueError("the schedule has no next run")


def _add_years(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year + years)
    except ValueError:
        # February 29th, as Go's AddDate normalizes it
        return date(day.year + years, 3, 1)


def check_timezone(timezone: str) -> str:
    _zone(timezone)
    return timezone


def normalize_timezone(timezone: str | None) -> str:
    """The zone to store for a schedule: UTC when it's missing or empty. A
    whitespace-only zone is returned as it is, so check_timezone still rejects it."""
    return timezone or "UTC"
