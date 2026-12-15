from datetime import UTC, datetime
from zoneinfo import ZoneInfo, available_timezones

from cronsim import CronSim, CronSimError


def _check_minutes(minutes: str) -> bool:
    """A single minute, every minute, or every Nth minute. CronSim alone also
    accepts steps like */61, which would silently run hourly."""
    if minutes == "*":
        return True
    if minutes.startswith("*/"):
        step = minutes[2:]
        return step.isdecimal() and 1 <= int(step) <= 59
    return minutes.isdecimal() and int(minutes) <= 59


def check_cron(cron: str) -> str:
    fields = cron.split()
    if len(fields) != 5 or not _check_minutes(fields[0]) or fields[3] != "*":
        raise ValueError(
            "must be a 5-field cron schedule with a minute, * or */N minutes,"
            " and every month"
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
