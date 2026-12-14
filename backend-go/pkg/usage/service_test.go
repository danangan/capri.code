package usage

import (
	"fmt"
	"path/filepath"
	"testing"
	"time"

	"github.com/danangan/capri/backend-go/pkg/db"
)

// A store with the app's tables, and runs and chats on some days.
func testService(t *testing.T, now time.Time) *UsageService {
	t.Helper()
	return testServiceAt(t, now, filepath.Join(t.TempDir(), "usage.db"))
}

func testServiceAt(t *testing.T, now time.Time, path string) *UsageService {
	t.Helper()
	store, err := NewStore(path)
	if err != nil {
		t.Fatal(err)
	}
	// The same format db.Now saves, for a run that starts on the day in UTC
	at := func(day time.Time, hour int) string {
		return fmt.Sprintf("%sT%02d:00:00.000000+00:00", day.Format("2006-01-02"), hour)
	}
	longAgo := now.AddDate(0, 0, -10)
	rows := []struct {
		sql  string
		args []any
	}{
		// Today: a run and a chat
		{`INSERT INTO runs (id, task_id, status, started_at, input_tokens, output_tokens)
			VALUES ('r1', 't1', 'success', ?, 100, 10)`, []any{at(now, 9)}},
		{`INSERT INTO chats (id, title, model, created_at, updated_at, input_tokens, output_tokens)
			VALUES ('c1', 'chat', 'm', ?, ?, 50, 5)`, []any{at(now, 10), at(now, 10)}},
		// Yesterday: a run
		{`INSERT INTO runs (id, task_id, status, started_at, input_tokens, output_tokens)
			VALUES ('r2', 't1', 'success', ?, 200, 20)`, []any{at(now.AddDate(0, 0, -1), 23)}},
		// Older than the week, so only the longer ranges and the total count it
		{`INSERT INTO runs (id, task_id, status, started_at, input_tokens, output_tokens)
			VALUES ('r3', 't1', 'success', ?, 1000, 100)`, []any{at(longAgo, 12)}},
	}
	for _, row := range rows {
		if err := store.DB.Exec(row.sql, row.args...).Error; err != nil {
			t.Fatal(err)
		}
	}
	service := NewUsageService(store)
	service.Now = func() time.Time { return now }
	return service
}

func TestGetFillsTheDaysWithNoUseAndSumsTheTokens(t *testing.T) {
	now := time.Date(2026, 12, 10, 18, 30, 0, 0, time.UTC)
	service := testService(t, now)
	got, err := service.Get(Days7)
	if err != nil {
		t.Fatal(err)
	}
	if len(got.Days) != Days7 {
		t.Fatalf("days = %d, want %d", len(got.Days), Days7)
	}
	if got.Days[0].Date != "2026-12-04" || got.Days[6].Date != "2026-12-10" {
		t.Errorf("the range is %s to %s", got.Days[0].Date, got.Days[6].Date)
	}
	today := got.Days[6]
	if today.InputTokens != 150 || today.OutputTokens != 15 {
		t.Errorf("today = %+v", today)
	}
	if today.TaskTokens != 110 || today.ChatTokens != 55 {
		t.Errorf("today's split = %d from tasks, %d from chats", today.TaskTokens, today.ChatTokens)
	}
	if today.TaskInputTokens != 100 || today.TaskOutputTokens != 10 || today.ChatInputTokens != 50 || today.ChatOutputTokens != 5 {
		t.Errorf("today's split by direction = %+v", today)
	}
	yesterday := got.Days[5]
	if yesterday.InputTokens != 200 || yesterday.OutputTokens != 20 {
		t.Errorf("yesterday = %+v", yesterday)
	}
	empty := got.Days[0]
	if empty.InputTokens != 0 || empty.OutputTokens != 0 || empty.TotalTokens() != 0 {
		t.Errorf("an empty day = %+v", empty)
	}
	// 110 + 55 + 220 in the week, and 1100 from before it
	if total := got.TotalTokens; total != 1100+110+55+220 {
		t.Errorf("total = %d", total)
	}
}

func TestGetOfAMonthLeavesOutOlderUse(t *testing.T) {
	now := time.Date(2026, 12, 10, 18, 30, 0, 0, time.UTC)
	service := testService(t, now)
	got, err := service.Get(Days30)
	if err != nil {
		t.Fatal(err)
	}
	// The run 10 days ago is in the month too, and the older one is only in the total
	var sum int
	for _, day := range got.Days {
		sum += day.TotalTokens()
	}
	if want := 110 + 55 + 220 + 1100; sum != want {
		t.Errorf("the month sums to %d, want %d", sum, want)
	}
	if got.TotalTokens != 1100+110+55+220 {
		t.Errorf("total = %d", got.TotalTokens)
	}
}

func TestGetCachesARangeForAnHour(t *testing.T) {
	now := time.Date(2026, 12, 10, 18, 30, 0, 0, time.UTC)
	path := filepath.Join(t.TempDir(), "usage.db")
	service := testServiceAt(t, now, path)
	cache, err := db.NewCacheStore(path)
	if err != nil {
		t.Fatal(err)
	}
	cache.Now = func() time.Time { return service.Now() }
	service.Cache = cache

	first, err := service.Get(Days7)
	if err != nil {
		t.Fatal(err)
	}
	at := func(day time.Time, hour int) string {
		return fmt.Sprintf("%sT%02d:00:00.000000+00:00", day.Format("2006-01-02"), hour)
	}
	// A run that starts after the first read, still inside the TTL, must not show up.
	if err := service.Store.DB.Exec(`INSERT INTO runs (id, task_id, status, started_at, input_tokens, output_tokens)
		VALUES ('r-late', 't1', 'success', ?, 400, 40)`, at(now, 20)).Error; err != nil {
		t.Fatal(err)
	}
	second, err := service.Get(Days7)
	if err != nil {
		t.Fatal(err)
	}
	if second.TotalTokens != first.TotalTokens {
		t.Errorf("within the TTL, total changed from %d to %d", first.TotalTokens, second.TotalTokens)
	}

	// Past the TTL the same range is recomputed and picks up the new run.
	service.Now = func() time.Time { return now.Add(2 * time.Hour) }
	third, err := service.Get(Days7)
	if err != nil {
		t.Fatal(err)
	}
	if third.TotalTokens == first.TotalTokens {
		t.Errorf("after the TTL, total is still %d, want it to include the new run", third.TotalTokens)
	}
}
