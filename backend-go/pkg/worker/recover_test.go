package worker

import (
	"context"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/config"
	"github.com/danangan/capri/backend-go/pkg/tasks"
)

// startRecovery makes a worker for a database with one task that has a run in progress.
func startRecovery(t *testing.T) (*Worker, string) {
	t.Helper()
	path := filepath.Join(t.TempDir(), "recover", "test.db")
	taskStore, err := tasks.NewTaskStore(path)
	if err != nil {
		t.Fatal(err)
	}
	runStore, err := tasks.NewRunStore(path)
	if err != nil {
		t.Fatal(err)
	}
	model := "test-model"
	taskID, err := tasks.NewTaskService(taskStore, runStore).CreateTask(tasks.TaskDTO{
		Instruction: "Say hello", Model: &model, TimeoutMinutes: 5,
	})
	if err != nil {
		t.Fatal(err)
	}
	if _, err := runStore.CreateRun(taskID, &model); err != nil {
		t.Fatal(err)
	}
	service := tasks.NewTaskService(taskStore, runStore)
	return NewWorker(service, config.Config{DatabasePath: path, MaxInterruptions: 6}), taskID
}

// onlyRun returns the one unfinished run the recovery database has.
func onlyRun(t *testing.T, w *Worker) string {
	t.Helper()
	ids, err := w.TaskService.ListUnfinishedRuns()
	if err != nil || len(ids) != 1 {
		t.Fatalf("%v, %v", ids, err)
	}
	return ids[0]
}

// setInterruptions records a run that is already interrupted, so recovering it doesn't
// count another interruption.
func setInterruptions(t *testing.T, w *Worker, runID string, count int) {
	t.Helper()
	err := w.TaskService.RunStore.DB.Model(&tasks.Run{}).Where("id = ?", runID).
		Updates(map[string]any{"status": tasks.RunInterrupted, "interruptions": count}).Error
	if err != nil {
		t.Fatal(err)
	}
}

func getRun(t *testing.T, w *Worker, runID string) *tasks.Run {
	t.Helper()
	run, err := w.TaskService.RunStore.GetRun(context.Background(), runID)
	if err != nil || run == nil {
		t.Fatalf("%v, %v", run, err)
	}
	return run
}

// A run below the limit keeps going, from its saved messages.
func TestARunBelowTheInterruptionLimitContinues(t *testing.T) {
	w, _ := startRecovery(t)
	w.StopSandbox = func(string) {}
	runID := onlyRun(t, w)
	setInterruptions(t, w, runID, 5)

	if err := w.recoverRuns(); err != nil {
		t.Fatal(err)
	}
	if run := getRun(t, w, runID); run.Status != tasks.RunInterrupted {
		t.Fatalf("status %s, want interrupted", run.Status)
	}
}

// A run that reaches the limit fails, such as one that makes the worker crash.
func TestARunAtTheInterruptionLimitFails(t *testing.T) {
	w, _ := startRecovery(t)
	w.StopSandbox = func(string) {}
	runID := onlyRun(t, w)
	setInterruptions(t, w, runID, 6)

	if err := w.recoverRuns(); err != nil {
		t.Fatal(err)
	}
	run := getRun(t, w, runID)
	if run.Status != tasks.RunFailed {
		t.Fatalf("status %s, want failed", run.Status)
	}
	if run.Result == nil || !strings.Contains(*run.Result, "interrupted 6 times") {
		t.Fatalf("result %v", run.Result)
	}
}

// A run the last worker left behind keeps its sandbox, which is stopped rather than
// deleted, so the run can continue with the files it already has.
func TestRecoveryStopsTheSandboxInsteadOfDeletingIt(t *testing.T) {
	w, _ := startRecovery(t)
	stopped, discarded := []string{}, []string{}
	w.StopSandbox = func(id string) { stopped = append(stopped, id) }
	w.DiscardSandbox = func(id string) { discarded = append(discarded, id) }

	ids, err := w.TaskService.ListUnfinishedRuns()
	if err != nil || len(ids) != 1 {
		t.Fatalf("%v, %v", ids, err)
	}
	if err := w.recoverRuns(); err != nil {
		t.Fatal(err)
	}
	if !slices.Equal(stopped, ids) {
		t.Fatalf("stopped %v, want %v", stopped, ids)
	}
	if len(discarded) != 0 {
		t.Fatalf("deleted %v, so the run starts over", discarded)
	}
}
