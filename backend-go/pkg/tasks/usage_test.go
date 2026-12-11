package tasks

import (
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

	page, err := service.ListRuns(taskID, 10, 0, nil, "desc")
	if err != nil || len(page.Items) != 1 {
		t.Fatalf("runs = %+v, %v", page, err)
	}
	got := page.Items[0]
	if got.InputTokens != 305 || got.OutputTokens != 30 || got.ContextTokens != 330 || got.ContextWindow != 32768 {
		t.Errorf("run usage = %+v", got)
	}
	tokens, err := service.GetTaskTokens(taskID)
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

	first, err := service.GetTaskTokens(taskID)
	if err != nil || first.InputTokens != 10 || first.OutputTokens != 1 {
		t.Fatalf("first = %+v, %v", first, err)
	}

	// Add more usage after the first read; cached value should still be returned.
	if err := runStore.DB.Model(&Run{}).Where("id = ?", "r1").Updates(map[string]any{"input_tokens": 999, "output_tokens": 99}).Error; err != nil {
		t.Fatal(err)
	}
	second, err := service.GetTaskTokens(taskID)
	if err != nil || second.InputTokens != 10 || second.OutputTokens != 1 {
		t.Fatalf("cached = %+v, %v", second, err)
	}

	// After TTL, it recomputes.
	service.CacheNow = func() time.Time { return now.Add(2 * time.Hour) }
	cache.Now = service.CacheNow
	third, err := service.GetTaskTokens(taskID)
	if err != nil || third.InputTokens != 999 || third.OutputTokens != 99 {
		t.Fatalf("after ttl = %+v, %v", third, err)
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
	_, err = service.GetTaskTokens("missing")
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
