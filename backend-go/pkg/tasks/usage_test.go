package tasks

import (
	"context"
	"path/filepath"
	"testing"
	"time"

	"github.com/danangan/capri/backend-go/pkg/db"
)

func TestRunUsageAddsUpAndTheTaskSumsItsRuns(t *testing.T) {
	path := filepath.Join(t.TempDir(), "tasks.db")
	taskStore, err := NewTaskStore(path)
	if err != nil {
		t.Fatal(err)
	}
	runStore, err := NewRunStore(path)
	if err != nil {
		t.Fatal(err)
	}
	service := NewTaskService(taskStore, runStore)
	service.ContextWindow = func(string) int { return 32768 }
	model := "m"
	taskID, err := service.CreateTask(TaskDTO{Instruction: "Do it", Model: &model, TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}
	run, err := service.StartNextRun()
	if err != nil || run == nil {
		t.Fatalf("start = %v, %v", run, err)
	}

	// Two steps, then a failed call that reports no context
	for _, usage := range [][3]int{{100, 10, 110}, {200, 20, 330}, {5, 0, 0}} {
		if err := service.AddUsage(run.ID, usage[0], usage[1], usage[2]); err != nil {
			t.Fatal(err)
		}
	}

	page, err := service.ListRuns(context.Background(), taskID, 10, 0, nil, "desc")
	if err != nil || len(page.Items) != 1 {
		t.Fatalf("runs = %+v, %v", page, err)
	}
	got := page.Items[0]
	if got.InputTokens != 305 || got.OutputTokens != 30 || got.ContextTokens != 330 || got.ContextWindow != 32768 {
		t.Errorf("run usage = %+v", got)
	}
	tokens, err := service.GetTaskTokens(context.Background(), taskID)
	if err != nil || tokens.InputTokens != 305 || tokens.OutputTokens != 30 {
		t.Errorf("task tokens = %+v, %v", tokens, err)
	}
}

func TestGetTaskTokensCachesForAnHour(t *testing.T) {
	path := filepath.Join(t.TempDir(), "tasks.db")
	taskStore, err := NewTaskStore(path)
	if err != nil {
		t.Fatal(err)
	}
	runStore, err := NewRunStore(path)
	if err != nil {
		t.Fatal(err)
	}
	service := NewTaskService(taskStore, runStore)
	cache, err := db.NewCacheStore(path)
	if err != nil {
		t.Fatal(err)
	}
	now := time.Date(2026, 12, 10, 12, 0, 0, 0, time.UTC)
	cache.Now = func() time.Time { return now }
	service.Cache = cache
	service.CacheNow = func() time.Time { return now }

	taskID, err := service.CreateTask(TaskDTO{Instruction: "Do it", TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}
	run := Run{ID: "r1", TaskID: taskID, Status: RunSuccess, StartedAt: "2026-12-10T00:00:00Z", InputTokens: 10, OutputTokens: 1}
	if err := runStore.DB.Create(&run).Error; err != nil {
		t.Fatal(err)
	}

	first, err := service.GetTaskTokens(context.Background(), taskID)
	if err != nil || first.InputTokens != 10 || first.OutputTokens != 1 {
		t.Fatalf("first = %+v, %v", first, err)
	}

	// Write the tokens behind the service, as a run's writers don't: the cached value is
	// still returned until its hour is up.
	if err := runStore.DB.Model(&Run{}).Where("id = ?", "r1").Updates(map[string]any{"input_tokens": 999, "output_tokens": 99}).Error; err != nil {
		t.Fatal(err)
	}
	second, err := service.GetTaskTokens(context.Background(), taskID)
	if err != nil || second.InputTokens != 10 || second.OutputTokens != 1 {
		t.Fatalf("cached = %+v, %v", second, err)
	}

	// After TTL, it recomputes.
	service.CacheNow = func() time.Time { return now.Add(2 * time.Hour) }
	cache.Now = service.CacheNow
	third, err := service.GetTaskTokens(context.Background(), taskID)
	if err != nil || third.InputTokens != 999 || third.OutputTokens != 99 {
		t.Fatalf("after ttl = %+v, %v", third, err)
	}
}

// TestTaskTokensCatchUpWhenARunEnds covers the page that's read before a run and again
// after it: the totals are cached, but the run's tokens reach them as soon as it records
// them, rather than when the cache's hour is up.
func TestTaskTokensCatchUpWhenARunEnds(t *testing.T) {
	path := filepath.Join(t.TempDir(), "tasks.db")
	taskStore, err := NewTaskStore(path)
	if err != nil {
		t.Fatal(err)
	}
	runStore, err := NewRunStore(path)
	if err != nil {
		t.Fatal(err)
	}
	service := NewTaskService(taskStore, runStore)
	cache, err := db.NewCacheStore(path)
	if err != nil {
		t.Fatal(err)
	}
	now := time.Date(2026, 12, 11, 12, 0, 0, 0, time.UTC)
	cache.Now = func() time.Time { return now }
	service.Cache = cache
	service.CacheNow = func() time.Time { return now }

	taskID, err := service.CreateTask(TaskDTO{Instruction: "Do it", TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}
	// The page opens before the first run, so 0 is cached for the task
	cached, err := service.GetTaskTokens(context.Background(), taskID)
	if err != nil || cached.InputTokens != 0 || cached.OutputTokens != 0 {
		t.Fatalf("before the run = %+v, %v", cached, err)
	}

	// The run starts, uses tokens and ends
	run, err := service.StartNextRun()
	if err != nil || run == nil {
		t.Fatalf("start = %v, %v", run, err)
	}
	if err := service.AddUsage(run.ID, 1200, 300, 1500); err != nil {
		t.Fatal(err)
	}
	if err := service.FinishRun(run.ID, RunSuccess, nil); err != nil {
		t.Fatal(err)
	}

	// The page's 15-second poll and its reload both show the run's tokens
	for _, later := range []time.Duration{15 * time.Second, time.Minute, 59 * time.Minute} {
		cache.Now = func() time.Time { return now.Add(later) }
		service.CacheNow = cache.Now
		totals, err := service.GetTaskTokens(context.Background(), taskID)
		if err != nil || totals.InputTokens != 1200 || totals.OutputTokens != 300 {
			t.Fatalf("%v after the run ended = %+v, %v", later, totals, err)
		}
	}

	// A later run adds to the total once it ends
	if err := service.RetryTask(taskID); err != nil {
		t.Fatal(err)
	}
	run, err = service.StartNextRun()
	if err != nil || run == nil {
		t.Fatalf("second start = %v, %v", run, err)
	}
	if err := service.AddUsage(run.ID, 800, 200, 1000); err != nil {
		t.Fatal(err)
	}
	totals, err := service.GetTaskTokens(context.Background(), taskID)
	if err != nil || totals.InputTokens != 2000 || totals.OutputTokens != 500 {
		t.Fatalf("while the second run goes = %+v, %v", totals, err)
	}
	if err := service.FinishRun(run.ID, RunSuccess, nil); err != nil {
		t.Fatal(err)
	}
	totals, err = service.GetTaskTokens(context.Background(), taskID)
	if err != nil || totals.InputTokens != 2000 || totals.OutputTokens != 500 {
		t.Fatalf("after the second run ended = %+v, %v", totals, err)
	}

	// The totals are still cached between runs, so writing a run's tokens behind the
	// service doesn't show until the hour is up
	if err := runStore.DB.Model(&Run{}).Where("id = ?", run.ID).
		Updates(map[string]any{"input_tokens": 9999}).Error; err != nil {
		t.Fatal(err)
	}
	totals, err = service.GetTaskTokens(context.Background(), taskID)
	if err != nil || totals.InputTokens != 2000 {
		t.Fatalf("cached after the runs = %+v, %v", totals, err)
	}
}

func TestGetTaskTokensUnknownTask(t *testing.T) {
	path := filepath.Join(t.TempDir(), "tasks.db")
	taskStore, err := NewTaskStore(path)
	if err != nil {
		t.Fatal(err)
	}
	runStore, err := NewRunStore(path)
	if err != nil {
		t.Fatal(err)
	}
	service := NewTaskService(taskStore, runStore)
	_, err = service.GetTaskTokens(context.Background(), "missing")
	if err == nil {
		t.Fatal("expected error")
	}
	if _, ok := err.(*TaskNotFoundError); !ok {
		t.Fatalf("err = %T %v", err, err)
	}
}

// TestStartNextRunStartsAnotherRunWhenOneIsGoing is what lets the worker do several runs
// at once: a run in progress doesn't stop another task from starting.
func TestStartNextRunStartsAnotherRunWhenOneIsGoing(t *testing.T) {
	path := filepath.Join(t.TempDir(), "tasks.db")
	taskStore, err := NewTaskStore(path)
	if err != nil {
		t.Fatal(err)
	}
	runStore, err := NewRunStore(path)
	if err != nil {
		t.Fatal(err)
	}
	service := NewTaskService(taskStore, runStore)
	service.ContextWindow = func(string) int { return 32768 }
	model := "m"
	for range 3 {
		if _, err := service.CreateTask(TaskDTO{Instruction: "Do it", Model: &model, TimeoutMinutes: 5}); err != nil {
			t.Fatal(err)
		}
	}

	started := map[string]bool{}
	for range 3 {
		run, err := service.StartNextRun()
		if err != nil || run == nil {
			t.Fatalf("start = %v, %v", run, err)
		}
		started[run.ID] = true
	}
	if len(started) != 3 {
		t.Fatalf("started %d runs, want 3: %+v", len(started), started)
	}
	// Nothing else is startable while the three are going
	if run, err := service.StartNextRun(); err != nil || run != nil {
		t.Fatalf("a fourth run started: %+v, %v", run, err)
	}
	for id := range started {
		if err := service.FinishRun(id, RunSuccess, nil); err != nil {
			t.Fatal(err)
		}
	}
}
