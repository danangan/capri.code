package tasks

import (
	"errors"
	"path/filepath"
	"testing"
)

func TestDisableEnableIdempotentForScheduledTask(t *testing.T) {
	taskStore, err := NewTaskStore(filepath.Join(t.TempDir(), "tasks.db"))
	if err != nil {
		t.Fatal(err)
	}
	runStore, err := NewRunStore(taskStore.Path)
	if err != nil {
		t.Fatal(err)
	}
	svc := NewTaskService(taskStore, runStore)
	schedule := "0 9 * * *"
	taskID, err := svc.CreateTask(TaskDTO{Instruction: "Daily", Schedule: &schedule, TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}

	if err := svc.DisableTask(taskID); err != nil {
		t.Fatalf("first disable: %v", err)
	}
	// Already disabled: should be a no-op, not a conflict.
	if err := svc.DisableTask(taskID); err != nil {
		t.Fatalf("second disable (idempotent): %v", err)
	}

	if err := svc.EnableTask(taskID); err != nil {
		t.Fatalf("first enable: %v", err)
	}
	if err := svc.EnableTask(taskID); err != nil {
		t.Fatalf("second enable (idempotent): %v", err)
	}
}

func TestDisableEnableOneTimeTaskStillConflicts(t *testing.T) {
	taskStore, err := NewTaskStore(filepath.Join(t.TempDir(), "tasks.db"))
	if err != nil {
		t.Fatal(err)
	}
	runStore, err := NewRunStore(taskStore.Path)
	if err != nil {
		t.Fatal(err)
	}
	svc := NewTaskService(taskStore, runStore)
	taskID, err := svc.CreateTask(TaskDTO{Instruction: "Once", TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}

	err = svc.DisableTask(taskID)
	var conflict *TaskConflictError
	if !errors.As(err, &conflict) {
		t.Fatalf("expected TaskConflictError, got %v", err)
	}
	if conflict.Message != "Only a scheduled task can be disabled or enabled" {
		t.Fatalf("message = %q", conflict.Message)
	}
}

func TestDisableEnableMissingTaskReturnsNotFound(t *testing.T) {
	taskStore, err := NewTaskStore(filepath.Join(t.TempDir(), "tasks.db"))
	if err != nil {
		t.Fatal(err)
	}
	runStore, err := NewRunStore(taskStore.Path)
	if err != nil {
		t.Fatal(err)
	}
	svc := NewTaskService(taskStore, runStore)

	for _, fn := range []func(string) error{svc.DisableTask, svc.EnableTask} {
		err := fn("nope")
		var nf *TaskNotFoundError
		if !errors.As(err, &nf) {
			t.Fatalf("expected TaskNotFoundError, got %v", err)
		}
	}
}
