package tasks

import (
	"path/filepath"
	"testing"
)

func TestDisabledTaskCanBeEnabledAndKeepsItOnUpdate(t *testing.T) {
	store, err := NewTaskStore(filepath.Join(t.TempDir(), "tasks.db"))
	if err != nil {
		t.Fatal(err)
	}
	schedule, disabled := "0 9 * * *", true
	taskID, err := store.CreateTask(TaskDTO{Instruction: "Daily", Schedule: &schedule, TimeoutMinutes: 5, Disabled: &disabled})
	if err != nil {
		t.Fatal(err)
	}

	if _, err := store.UpdateTask(taskID, TaskDTO{Instruction: "Daily 2", Schedule: &schedule, TimeoutMinutes: 5}); err != nil {
		t.Fatal(err)
	}
	task, err := store.GetTask(taskID)
	if err != nil || !task.Disabled || task.NextRunAt != nil {
		t.Fatalf("after update: %+v, %v", task, err)
	}

	enabled, err := store.SetDisabled(taskID, false)
	if err != nil || !enabled {
		t.Fatalf("enable = %v, %v", enabled, err)
	}
	task, err = store.GetTask(taskID)
	if err != nil || task.Disabled || task.NextRunAt == nil || task.Status != TaskScheduled {
		t.Fatalf("after enable: %+v, %v", task, err)
	}

	// Enabling an already-enabled scheduled task is an idempotent no-op.
	enabled, err = store.SetDisabled(taskID, false)
	if err != nil || enabled {
		t.Fatalf("second enable = %v, %v (want changed=false)", enabled, err)
	}
}

func TestSetDisabledOnAlreadyDisabledScheduledTaskIsNoop(t *testing.T) {
	store, err := NewTaskStore(filepath.Join(t.TempDir(), "tasks.db"))
	if err != nil {
		t.Fatal(err)
	}
	schedule, disabled := "0 9 * * *", true
	taskID, err := store.CreateTask(TaskDTO{Instruction: "Daily", Schedule: &schedule, TimeoutMinutes: 5, Disabled: &disabled})
	if err != nil {
		t.Fatal(err)
	}

	changed, err := store.SetDisabled(taskID, true)
	if err != nil || changed {
		t.Fatalf("disable already-disabled = %v, %v (want changed=false)", changed, err)
	}
	task, err := store.GetTask(taskID)
	if err != nil || !task.Disabled || task.Status != TaskScheduled {
		t.Fatalf("after no-op disable: %+v, %v", task, err)
	}
}

func TestSetDisabledOnOneTimeTaskReturnsNoChange(t *testing.T) {
	store, err := NewTaskStore(filepath.Join(t.TempDir(), "tasks.db"))
	if err != nil {
		t.Fatal(err)
	}
	taskID, err := store.CreateTask(TaskDTO{Instruction: "Once", TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}
	changed, err := store.SetDisabled(taskID, true)
	if err != nil || changed {
		t.Fatalf("disable one-time = %v, %v (want changed=false)", changed, err)
	}
}
