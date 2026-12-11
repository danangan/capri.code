package tasks

import (
	"path/filepath"
	"testing"
)

func strPtr(v string) *string { return &v }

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

func TestUpdateTaskConvertingPendingOneTimeToScheduledNormalizesQueue(t *testing.T) {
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

	schedule := "0 9 * * 1"
	changed, err := store.UpdateTask(taskID, TaskDTO{
		Instruction: "Once", Schedule: &schedule, Timezone: strPtr("UTC"), TimeoutMinutes: 5,
	})
	if err != nil || !changed {
		t.Fatalf("update = %v, %v", changed, err)
	}
	task, err = store.GetTask(taskID)
	if err != nil {
		t.Fatal(err)
	}
	if task.Status != TaskScheduled || task.Queued || task.Schedule == nil || task.NextRunAt == nil || task.Disabled {
		t.Fatalf("after update: status=%s queued=%v schedule=%v next=%v disabled=%v", task.Status, task.Queued, task.Schedule, task.NextRunAt, task.Disabled)
	}
	startable, err := store.ListStartableTasks()
	if err != nil {
		t.Fatal(err)
	}
	if len(startable) != 0 {
		t.Fatalf("startable = %+v", startable)
	}
}

func TestUpdateTaskConvertingPendingOneTimeToDisabledScheduleNormalizesQueue(t *testing.T) {
	store, err := NewTaskStore(filepath.Join(t.TempDir(), "tasks.db"))
	if err != nil {
		t.Fatal(err)
	}
	taskID, err := store.CreateTask(TaskDTO{Instruction: "Once", TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}
	schedule, disabled := "0 9 * * 1", true
	changed, err := store.UpdateTask(taskID, TaskDTO{
		Instruction: "Once", Schedule: &schedule, Timezone: strPtr("UTC"), Disabled: &disabled, TimeoutMinutes: 5,
	})
	if err != nil || !changed {
		t.Fatalf("update = %v, %v", changed, err)
	}
	task, err := store.GetTask(taskID)
	if err != nil {
		t.Fatal(err)
	}
	// Must not be left as disabled+queued/pending.
	if task.Status != TaskScheduled || task.Queued || !task.Disabled || task.NextRunAt != nil {
		t.Fatalf("after update: status=%s queued=%v disabled=%v next=%v", task.Status, task.Queued, task.Disabled, task.NextRunAt)
	}

	enabled, err := store.SetDisabled(taskID, false)
	if err != nil || !enabled {
		t.Fatalf("enable = %v, %v", enabled, err)
	}
	task, err = store.GetTask(taskID)
	if err != nil {
		t.Fatal(err)
	}
	// After enabling it should follow normal schedule, not run immediately.
	if task.Status != TaskScheduled || task.Queued || task.Disabled || task.NextRunAt == nil {
		t.Fatalf("after enable: status=%s queued=%v disabled=%v next=%v", task.Status, task.Queued, task.Disabled, task.NextRunAt)
	}
	startable, err := store.ListStartableTasks()
	if err != nil {
		t.Fatal(err)
	}
	if len(startable) != 0 {
		t.Fatalf("startable after enable = %+v", startable)
	}
}

func TestUpdateTaskConvertingFinishedOneTimeToScheduledKeepsNonQueued(t *testing.T) {
	shared := filepath.Join(t.TempDir(), "shared.db")
	store, err := NewTaskStore(shared)
	if err != nil {
		t.Fatal(err)
	}
	runStore, err := NewRunStore(shared)
	if err != nil {
		t.Fatal(err)
	}
	svc := NewTaskService(store, runStore)

	taskID, err := store.CreateTask(TaskDTO{Instruction: "Once", TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}
	started, err := store.MarkStarted(taskID)
	if err != nil || started == nil {
		t.Fatalf("start: %+v %v", started, err)
	}
	runID, err := runStore.CreateRun(taskID, nil)
	if err != nil {
		t.Fatal(err)
	}
	if err := svc.FinishRun(runID, RunSuccess, strPtr("ok")); err != nil {
		t.Fatal(err)
	}
	task, err := store.GetTask(taskID)
	if err != nil || task.Queued || task.Status != TaskSuccess {
		t.Fatalf("before convert: status=%s queued=%v err=%v", task.Status, task.Queued, err)
	}

	schedule := "0 9 * * 1"
	changed, err := store.UpdateTask(taskID, TaskDTO{
		Instruction: "Once", Schedule: &schedule, Timezone: strPtr("UTC"), TimeoutMinutes: 5,
	})
	if err != nil || !changed {
		t.Fatalf("update = %v, %v", changed, err)
	}
	task, err = store.GetTask(taskID)
	if err != nil {
		t.Fatal(err)
	}
	if task.Queued || task.Schedule == nil || task.NextRunAt == nil || task.Disabled {
		t.Fatalf("after convert: status=%s queued=%v schedule=%v next=%v disabled=%v", task.Status, task.Queued, task.Schedule, task.NextRunAt, task.Disabled)
	}
	// Latest run status is preserved (same as before); the task is configured as scheduled.
	if task.Status != TaskSuccess {
		t.Fatalf("expected last run status preserved, got %s", task.Status)
	}
	startable, err := store.ListStartableTasks()
	if err != nil {
		t.Fatal(err)
	}
	if len(startable) != 0 {
		t.Fatalf("startable = %+v", startable)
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
	// A one-time task converted to scheduled behaves like a created scheduled task:
	// it follows its schedule instead of being queued for an immediate run.
	if task.Status != TaskScheduled || task.Queued || task.Schedule == nil || task.NextRunAt == nil {
		t.Fatalf("after update: status=%s queued=%v schedule=%v next=%v", task.Status, task.Queued, task.Schedule, task.NextRunAt)
	}
}

// An empty time zone is stored as UTC, like a missing one, on create and on update.
func TestEmptyTimezoneIsStoredAsUTC(t *testing.T) {
	store, err := NewTaskStore(filepath.Join(t.TempDir(), "tasks.db"))
	if err != nil {
		t.Fatal(err)
	}
	schedule := "0 9 * * *"
	taskID, err := store.CreateTask(TaskDTO{
		Instruction: "Daily", Schedule: &schedule, Timezone: strPtr(""), TimeoutMinutes: 5,
	})
	if err != nil {
		t.Fatal(err)
	}
	task, err := store.GetTask(taskID)
	if err != nil {
		t.Fatal(err)
	}
	if task.Timezone == nil || *task.Timezone != "UTC" || task.NextRunAt == nil {
		t.Fatalf("created task = %+v", task)
	}

	changed, err := store.UpdateTask(taskID, TaskDTO{
		Instruction: "Daily", Schedule: &schedule, Timezone: strPtr(""), TimeoutMinutes: 5,
	})
	if err != nil || !changed {
		t.Fatalf("update = %v, %v", changed, err)
	}
	task, err = store.GetTask(taskID)
	if err != nil {
		t.Fatal(err)
	}
	if task.Timezone == nil || *task.Timezone != "UTC" || task.NextRunAt == nil {
		t.Fatalf("updated task = %+v", task)
	}
}
