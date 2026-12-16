"""backend-go's tasks/schedule_test.go."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from capri.core.tasks.schedule import (
    check_cron,
    check_timezone,
    next_run,
    normalize_timezone,
)

NEW_YORK = ZoneInfo("America/New_York")


@pytest.mark.parametrize(
    "cron", ["* * * * *", "*/5 * * * *", "0 */3 * * *", "30 9 * * 1-5", "30 10 * * 1,3"]
)
def test_supported_schedules_are_accepted(cron):
    assert check_cron(cron) == cron


@pytest.mark.parametrize(
    "cron",
    [
        "*/61 * * * *",
        "* * * 1 *",
        "60 * * * *",
        "* * * *",
        "0 0 0 0 0",
        # A day of the month or every N weeks, which the form no longer offers
        "0 0 1 * *",
        "0 9 15 * *",
        "0 9 * * 1/2",
        "0 9 * * */2",
    ],
)
def test_other_schedules_are_rejected(cron):
    with pytest.raises(ValueError):
        check_cron(cron)


def test_a_schedule_is_normalized():
    assert check_cron(" 0  1/2 * * * ") == "0 1/2 * * *"


def test_next_run_uses_the_timezone():
    after = datetime(2026, 1, 1, tzinfo=UTC)
    # 09:30 in Jakarta is 02:30 UTC
    assert next_run("30 9 * * *", "Asia/Jakarta", after) == datetime(
        2026, 1, 1, 2, 30, tzinfo=UTC
    )


def test_next_run_skips_unmatched_days():
    after = datetime(2026, 1, 1, tzinfo=UTC)  # Thursday
    assert next_run("0 12 * * 1", "UTC", after).weekday() == 0


def test_a_time_in_the_spring_forward_gap_is_skipped():
    # 2026-03-08 in New York springs forward at 02:00 to 03:00, so 02:30 doesn't exist
    after = datetime(2026, 3, 8, 1, tzinfo=NEW_YORK)
    assert next_run("30 2 * * *", "America/New_York", after) == datetime(
        2026, 3, 9, 2, 30, tzinfo=NEW_YORK
    )


def fall_back(hour: int, minute: int, fold: int) -> datetime:
    """2026-11-01 in New York, which falls back at 02:00 to 01:00."""
    return datetime(2026, 11, 1, hour, minute, tzinfo=NEW_YORK, fold=fold)


def test_a_repeated_time_runs_at_its_first_occurrence():
    # PEP 495: an ambiguous time is never equal to one in another zone
    expected = fall_back(1, 30, fold=0).astimezone(UTC)
    assert next_run("30 1 * * *", "America/New_York", fall_back(0, 30, 0)) == expected
    assert fall_back(1, 30, fold=0).utcoffset() == timedelta(hours=-4)


def test_a_repeated_time_runs_at_its_second_occurrence_after_the_first():
    expected = fall_back(1, 30, fold=1).astimezone(UTC)
    after = fall_back(1, 45, fold=0)
    assert next_run("30 1 * * *", "America/New_York", after) == expected
    assert expected == datetime(2026, 11, 1, 6, 30, tzinfo=UTC)


def test_every_minute_continues_into_the_repeated_hour():
    expected = fall_back(1, 0, fold=1).astimezone(UTC)
    assert next_run("* * * * *", "America/New_York", fall_back(1, 59, 0)) == expected


def test_every_two_weeks_still_runs_for_old_schedules():
    # 2026-01-01 is a Thursday. The first Monday is the 5th, then the 19th.
    first = next_run("0 9 * * 1/2", "UTC", datetime(2026, 1, 1, tzinfo=UTC))
    assert first == datetime(2026, 1, 5, 9, tzinfo=UTC)
    assert next_run("0 9 * * 1/2", "UTC", first) == datetime(2026, 1, 19, 9, tzinfo=UTC)


def test_an_hour_step_starts_at_its_base():
    after = datetime(2026, 1, 1, 2, tzinfo=UTC)
    assert next_run("0 1/2 * * *", "UTC", after) == datetime(2026, 1, 1, 3, tzinfo=UTC)


def test_a_day_of_month_or_weekday_matches_when_both_are_restricted():
    monday = datetime(2026, 6, 8, 8, tzinfo=UTC)
    assert next_run("0 9 15 * 1", "UTC", monday) == datetime(2026, 6, 8, 9, tzinfo=UTC)
    sunday = datetime(2026, 6, 14, 8, tzinfo=UTC)
    assert next_run("0 9 15 * 1", "UTC", sunday) == datetime(2026, 6, 15, 9, tzinfo=UTC)


def test_check_timezone():
    assert check_timezone("Europe/Berlin") == "Europe/Berlin"
    for timezone in ("Mars/Olympus", "../etc", normalize_timezone("   ")):
        with pytest.raises(ValueError):
            check_timezone(timezone)


@pytest.mark.parametrize("timezone", [None, ""])
def test_a_missing_timezone_is_utc(timezone):
    assert normalize_timezone(timezone) == "UTC"
    assert normalize_timezone("Asia/Jakarta") == "Asia/Jakarta"
