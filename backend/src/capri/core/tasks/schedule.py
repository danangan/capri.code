from datetime import UTC, datetime
from zoneinfo import ZoneInfo, available_timezones

from cronsim import CronSim, CronSimError


def check_cron(cron: str) -> str:
    fields = cron.split()
    # A single minute means it can't run more than once an hour
    if len(fields) != 5 or not fields[0].isdecimal() or fields[3] != "*":
        raise ValueError(
            "must be a 5-field cron schedule with a single minute and every month"
        )
    try:
        next(CronSim(cron, datetime.now(UTC)))
    except (CronSimError, StopIteration) as e:
        raise ValueError("not a valid cron schedule") from e
    return " ".join(fields)


def check_timezone(timezone: str) -> str:
    if timezone not in available_timezones():
        raise ValueError("not a known time zone")
    return timezone


def next_run(cron: str, timezone: str, after: datetime | None = None) -> datetime:
    """The cron schedule is in the time zone's local time, including its DST."""
    after = after or datetime.now(UTC)
    return next(CronSim(cron, after.astimezone(ZoneInfo(timezone)))).astimezone(UTC)
