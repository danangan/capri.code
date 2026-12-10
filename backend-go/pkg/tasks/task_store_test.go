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
}

func TestUpdateTaskDisablingClearsQueuedScheduledTask(t *testing.T) {
	store, err := NewTaskStore(filepath.Join(t.TempDir(), "tasks.db"))
	if err != nil {
		t.Fatal(err)
	}
	schedule := "0 9 * * *"
	taskID, err := store.CreateTask(TaskDTO{Instruction: "Daily", Schedule: &schedule, TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}
	// Simulate a queued scheduled run (e.g. manually queued/retry-queued state).
	if err := store.DB.Model(&Task{}).Where("id = ?", taskID).Update("queued", true).Error; err != nil {
		t.Fatal(err)
	}
	task, err := store.GetTask(taskID)
	if err != nil || task.Status != TaskPending || !task.Queued {
		t.Fatalf("before disable: %+v, %v", task, err)
	}

	disabled := true
	changed, err := store.UpdateTask(taskID, TaskDTO{Instruction: "Daily", Schedule: &schedule, TimeoutMinutes: 5, Disabled: &disabled})
	if err != nil || !changed {
		t.Fatalf("update = %v, %v", changed, err)
	}
	task, err = store.GetTask(taskID)
	if err != nil {
		t.Fatal(err)
	}
	if task.Disabled != true || task.Queued {
		t.Fatalf("after disable via update: disabled=%v queued=%v status=%s", task.Disabled, task.Queued, task.Status)
	}
	if task.Status != TaskScheduled {
		t.Fatalf("status after disable via update = %s, want %s", task.Status, TaskScheduled)
	}
	startable, err := store.ListStartableTasks()
	if err != nil {
		t.Fatal(err)
	}
	for _, st := range startable {
		if st.ID == taskID {
			t.Fatalf("disabled task should not be startable: %+v", st)
		}
	}
}

func TestUpdateTaskDisablingNonQueuedScheduledTask(t *testing.T) {
	store, err := NewTaskStore(filepath.Join(t.TempDir(), "tasks.db"))
	if err != nil {
		t.Fatal(err)
	}
	schedule := "0 9 * * *"
	taskID, err := store.CreateTask(TaskDTO{Instruction: "Daily", Schedule: &schedule, TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}
	disabled := true
	changed, err := store.UpdateTask(taskID, TaskDTO{Instruction: "Daily", Schedule: &schedule, TimeoutMinutes: 5, Disabled: &disabled})
	if err != nil || !changed {
		t.Fatalf("update = %v, %v", changed, err)
	}
	task, err := store.GetTask(taskID)
	if err != nil {
		t.Fatal(err)
	}
	if !task.Disabled || task.Queued || task.Status != TaskScheduled {
		t.Fatalf("after disable: disabled=%v queued=%v status=%s", task.Disabled, task.Queued, task.Status)
	}
}
