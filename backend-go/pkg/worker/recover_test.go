package worker

import (
	"path/filepath"
	"slices"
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
	return NewWorker(service, config.Config{DatabasePath: path}), taskID
}

// A run interrupted many times still continues. The worker used to fail one after three
// interruptions, which ended long runs on a machine that kept restarting.
func TestARunInterruptedManyTimesStillContinues(t *testing.T) {
	w, _ := startRecovery(t)
	w.StopSandbox = func(string) {}

	ids, err := w.TaskService.ListUnfinishedRuns()
	if err != nil || len(ids) != 1 {
		t.Fatalf("%v, %v", ids, err)
	}
	runID := ids[0]
	if err := w.TaskService.RunStore.DB.Model(&tasks.Run{}).Where("id = ?", runID).
		Update("interruptions", 4).Error; err != nil {
		t.Fatal(err)
	}

	if err := w.recoverRuns(); err != nil {
		t.Fatal(err)
	}

	run, err := w.TaskService.RunStore.GetRun(runID)
	if err != nil {
		t.Fatal(err)
	}
	if run.Status != tasks.RunInterrupted {
		t.Fatalf("status %s, want interrupted", run.Status)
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
