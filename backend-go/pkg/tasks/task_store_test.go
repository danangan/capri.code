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

func TestUpdateTaskConvertingScheduledToOneTimeQueuesNeverRunTask(t *testing.T) {
	store, err := NewTaskStore(filepath.Join(t.TempDir(), "tasks.db"))
	if err != nil {
		t.Fatal(err)
	}
	schedule := "0 9 * * *"
	taskID, err := store.CreateTask(TaskDTO{Instruction: "Daily", Schedule: &schedule, TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}
	task, err := store.GetTask(taskID)
	if err != nil || task.Status != TaskScheduled || task.Queued {
		t.Fatalf("before update: %+v, %v", task, err)
	}

	changed, err := store.UpdateTask(taskID, TaskDTO{Instruction: "Daily", Schedule: nil, TimeoutMinutes: 5})
	if err != nil || !changed {
		t.Fatalf("update = %v, %v", changed, err)
	}
	task, err = store.GetTask(taskID)
	if err != nil {
		t.Fatal(err)
	}
	if task.Status != TaskPending || !task.Queued || task.Schedule != nil || task.Disabled {
		t.Fatalf("after update: status=%s queued=%v schedule=%v disabled=%v", task.Status, task.Queued, task.Schedule, task.Disabled)
	}
	startable, err := store.ListStartableTasks()
	if err != nil {
		t.Fatal(err)
	}
	if len(startable) != 1 || startable[0].ID != taskID {
		t.Fatalf("startable = %+v", startable)
	}
}

func TestUpdateTaskConvertingDisabledScheduledToOneTimeQueuesNeverRunTask(t *testing.T) {
	store, err := NewTaskStore(filepath.Join(t.TempDir(), "tasks.db"))
	if err != nil {
		t.Fatal(err)
	}
	schedule, disabled := "0 9 * * *", true
	taskID, err := store.CreateTask(TaskDTO{Instruction: "Daily", Schedule: &schedule, TimeoutMinutes: 5, Disabled: &disabled})
	if err != nil {
		t.Fatal(err)
	}

	changed, err := store.UpdateTask(taskID, TaskDTO{Instruction: "Daily", Schedule: nil, TimeoutMinutes: 5})
	if err != nil || !changed {
		t.Fatalf("update = %v, %v", changed, err)
	}
	task, err := store.GetTask(taskID)
	if err != nil {
		t.Fatal(err)
	}
	if task.Status != TaskPending || !task.Queued || task.Disabled {
		t.Fatalf("after update: status=%s queued=%v disabled=%v", task.Status, task.Queued, task.Disabled)
	}
}

func TestUpdateTaskConvertingScheduledWithQueuedRunKeepsQueued(t *testing.T) {
	store, err := NewTaskStore(filepath.Join(t.TempDir(), "tasks.db"))
	if err != nil {
		t.Fatal(err)
	}
	schedule := "0 9 * * *"
	taskID, err := store.CreateTask(TaskDTO{Instruction: "Daily", Schedule: &schedule, TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}
	// Simulate a queued scheduled task (e.g. retried/queued).
	if err := store.DB.Model(&Task{}).Where("id = ?", taskID).Update("queued", true).Error; err != nil {
		t.Fatal(err)
	}

	changed, err := store.UpdateTask(taskID, TaskDTO{Instruction: "Daily", Schedule: nil, TimeoutMinutes: 5})
	if err != nil || !changed {
		t.Fatalf("update = %v, %v", changed, err)
	}
	task, err := store.GetTask(taskID)
	if err != nil {
		t.Fatal(err)
	}
	if task.Status != TaskPending || !task.Queued {
		t.Fatalf("after update: status=%s queued=%v", task.Status, task.Queued)
	}
}

func TestUpdateTaskConvertingOneTimeToScheduledStillWorks(t *testing.T) {
	store, err := NewTaskStore(filepath.Join(t.TempDir(), "tasks.db"))
	if err != nil {
		t.Fatal(err)
	}
	taskID, err := store.CreateTask(TaskDTO{Instruction: "Once", TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}
	task, err := store.GetTask(taskID)
	if err != nil || task.Status != TaskPending || !task.Queued {
		t.Fatalf("before update: %+v, %v", task, err)
	}

	schedule := "0 9 * * *"
	changed, err := store.UpdateTask(taskID, TaskDTO{Instruction: "Once", Schedule: &schedule, TimeoutMinutes: 5})
	if err != nil || !changed {
		t.Fatalf("update = %v, %v", changed, err)
	}
	task, err = store.GetTask(taskID)
	if err != nil {
		t.Fatal(err)
	}
	// A pending one-time converted to scheduled keeps its queued flag (becomes a pending scheduled task).
	if task.Status != TaskPending || !task.Queued || task.Schedule == nil || task.NextRunAt == nil {
		t.Fatalf("after update: status=%s queued=%v schedule=%v next=%v", task.Status, task.Queued, task.Schedule, task.NextRunAt)
	}
}
