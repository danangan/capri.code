package tasks

import (
	"testing"
	"time"
)

func TestCheckCron(t *testing.T) {
	valid := []string{"* * * * *", "*/5 * * * *", "0 */3 * * *", "30 9 * * 1-5", "30 10 * * 1,3"}
	for _, cron := range valid {
		if _, err := CheckCron(cron); err != nil {
			t.Errorf("%q was rejected: %v", cron, err)
		}
	}
	invalid := []string{
		"*/61 * * * *", "* * * 1 *", "60 * * * *", "* * * *", "0 0 0 0 0",
		// A day of the month or every N weeks, which the form no longer offers
		"0 0 1 * *", "0 9 15 * *", "0 9 * * 1/2", "0 9 * * */2",
	}
	for _, cron := range invalid {
		if _, err := CheckCron(cron); err == nil {
			t.Errorf("%q was accepted", cron)
		}
	}
}

func TestNextRunUsesTheTimezone(t *testing.T) {
	after := time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC)
	next, err := NextRun("30 9 * * *", "Asia/Jakarta", &after)
	if err != nil {
		t.Fatal(err)
	}
	// 09:30 in Jakarta is 02:30 UTC
	want := time.Date(2026, 1, 1, 2, 30, 0, 0, time.UTC)
	if !next.Equal(want) {
		t.Fatalf("next = %s, want %s", next, want)
	}
}

func TestNextRunSkipsUnmatchedDays(t *testing.T) {
	after := time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC) // Thursday
	next, err := NextRun("0 12 * * 1", "UTC", &after)
	if err != nil {
		t.Fatal(err)
	}
	if next.Weekday() != time.Monday {
		t.Fatalf("next = %s (%s)", next, next.Weekday())
	}
}

func TestCheckTimezone(t *testing.T) {
	if _, err := CheckTimezone("Europe/Berlin"); err != nil {
		t.Fatal(err)
	}
	if _, err := CheckTimezone("Mars/Olympus"); err == nil {
		t.Fatal("an unknown time zone was accepted")
	}
}

func TestNormalizeTimezone(t *testing.T) {
	for _, timezone := range []*string{nil, strPtr("")} {
		if got := NormalizeTimezone(timezone); got != "UTC" {
			t.Fatalf("NormalizeTimezone(%v) = %q, want UTC", timezone, got)
		}
	}
	if got := NormalizeTimezone(strPtr("Asia/Jakarta")); got != "Asia/Jakarta" {
		t.Fatalf("NormalizeTimezone = %q", got)
	}
	// Whitespace is left for CheckTimezone to reject
	if _, err := CheckTimezone(NormalizeTimezone(strPtr("   "))); err == nil {
		t.Fatal("a whitespace-only time zone was accepted")
	}
}

// Tasks saved before CheckCron rejected weekday steps still run every 2 weeks

func TestNextRun_DSTFallBack_RepeatedHour(t *testing.T) {
	loc, err := time.LoadLocation("America/New_York")
	if err != nil {
		t.Fatal(err)
	}
	// 2026-11-01 in America/New_York falls back at 2:00 AM -> 1:00 AM.
	// 01:30 local occurs twice (EDT then EST). The second (EST, 06:30 UTC)
	// is still in the future when "after" is 01:45 EDT (05:45 UTC).
	after := time.Date(2026, 11, 1, 1, 45, 0, 0, loc) // 01:45 EDT
	next, err := NextRun("30 1 * * *", "America/New_York", &after)
	if err != nil {
		t.Fatal(err)
	}
	local := next.In(loc)
	if local.Day() != 1 || local.Hour() != 1 || local.Minute() != 30 {
		t.Fatalf("next local = %s, want 2026-11-01 01:30 local (second fall-back occurrence)", local.Format(time.RFC3339))
	}
	if local.Month() != time.November || local.Year() != 2026 {
		t.Fatalf("next local = %s, want 2026-11-01", local.Format(time.RFC3339))
	}
	_, off := local.Zone()
	if off != -5*3600 {
		t.Fatalf("offset = %d, want EST (-5h) repeated occurrence", off)
	}
}

func TestNextRun_DSTFallBack_RepeatedHourEveryMinute(t *testing.T) {
	loc, err := time.LoadLocation("America/New_York")
	if err != nil {
		t.Fatal(err)
	}
	// After 01:59:00 EDT, the next "* * * * *" minute should be 01:00:00 EST
	// (the first minute of the repeated hour), not 02:00:00 EST.
	after := time.Date(2026, 11, 1, 1, 59, 0, 0, loc) // 01:59 EDT
	next, err := NextRun("* * * * *", "America/New_York", &after)
	if err != nil {
		t.Fatal(err)
	}
	local := next.In(loc)
	if local.Day() != 1 || local.Hour() != 1 || local.Minute() != 0 {
		t.Fatalf("next local = %s, want 2026-11-01 01:00 local (first repeated-hour minute)", local.Format(time.RFC3339))
	}
	_, off := local.Zone()
	if off != -5*3600 {
		t.Fatalf("offset = %d, want EST (-5h)", off)
	}
}

func TestNextRun_DSTFallBack_FirstOccurrenceStillReturned(t *testing.T) {
	loc, err := time.LoadLocation("America/New_York")
	if err != nil {
		t.Fatal(err)
	}
	// Before the first 01:30 (EDT) on fall-back day, NextRun should return the
	// first occurrence, not skip to the repeated one.
	after := time.Date(2026, 11, 1, 0, 30, 0, 0, loc) // 00:30 EDT
	next, err := NextRun("30 1 * * *", "America/New_York", &after)
	if err != nil {
		t.Fatal(err)
	}
	local := next.In(loc)
	if local.Day() != 1 || local.Hour() != 1 || local.Minute() != 30 {
		t.Fatalf("next local = %s, want 2026-11-01 01:30 local", local.Format(time.RFC3339))
	}
	_, off := local.Zone()
	if off != -4*3600 {
		t.Fatalf("offset = %d, want EDT (-4h) first occurrence", off)
	}
}
func TestNextRunBiweekly(t *testing.T) {
	// 2026-01-01 is a Thursday. The first Monday is the 5th, then the 19th.
	after := time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC)
	first, err := NextRun("0 9 * * 1/2", "UTC", &after)
	if err != nil {
		t.Fatal(err)
	}
	if want := time.Date(2026, 1, 5, 9, 0, 0, 0, time.UTC); !first.Equal(want) {
		t.Fatalf("first = %s, want %s", first, want)
	}
	second, err := NextRun("0 9 * * 1/2", "UTC", &first)
	if err != nil {
		t.Fatal(err)
	}
	if want := time.Date(2026, 1, 19, 9, 0, 0, 0, time.UTC); !second.Equal(want) {
		t.Fatalf("second = %s, want %s", second, want)
	}
}
