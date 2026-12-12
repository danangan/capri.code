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

func TestNextRun_HourSingleBaseStep(t *testing.T) {
	// "0 1/2 * * *" means minute 0, every 2 hours starting at 01:00 => 01:00,03:00,05:00,...
	norm, err := CheckCron("0 1/2 * * *")
	if err != nil {
		t.Fatalf("CheckCron rejected schedule: %v", err)
	}
	if norm != "0 1/2 * * *" {
		t.Fatalf("normalized = %q", norm)
	}

	after := time.Date(2026, 1, 1, 2, 0, 0, 0, time.UTC) // after 02:00 UTC
	next, err := NextRun("0 1/2 * * *", "UTC", &after)
	if err != nil {
		t.Fatal(err)
	}
	want := time.Date(2026, 1, 1, 3, 0, 0, 0, time.UTC)
	if !next.Equal(want) {
		t.Fatalf("next=%s want=%s", next.UTC().Format(time.RFC3339), want.Format(time.RFC3339))
	}
}
