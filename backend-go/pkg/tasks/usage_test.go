package tasks

import (
	"path/filepath"
	"testing"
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
	task, err := service.GetTask(taskID)
	if err != nil || task.InputTokens != 305 || task.OutputTokens != 30 {
		t.Errorf("task usage = %+v, %v", task, err)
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
