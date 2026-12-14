package tasks

import (
	"context"
	"path/filepath"
	"testing"
)

func strPtr(v string) *string { return &v }

func TestReadPathsRespectCanceledContext(t *testing.T) {
	store, err := NewTaskStore(filepath.Join(t.TempDir(), "tasks.db"))
	if err != nil {
		t.Fatal(err)
	}
	taskID, err := store.CreateTask(TaskDTO{Instruction: "Do it", TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}

	ctx, cancel := context.WithCancel(context.Background())
	cancel()

	if _, err := store.GetTask(ctx, taskID); err == nil {
		t.Fatal("GetTask: want error for canceled context")
	}
	if _, err := store.ListTasks(ctx, 10, 0, "", nil, nil, nil); err == nil {
		t.Fatal("ListTasks: want error for canceled context")
	}
	if _, err := store.TokenTotals(ctx, taskID); err == nil {
		t.Fatal("TokenTotals: want error for canceled context")
	}

	runStore, err := NewRunStore(store.Path)
	if err != nil {
		t.Fatal(err)
	}
	runID, err := runStore.CreateRun(taskID, nil)
	if err != nil {
		t.Fatal(err)
	}
	if err := runStore.AddLog(runID, map[string]any{"type": "ai", "content": "hi"}); err != nil {
		t.Fatal(err)
	}

	if _, err := runStore.GetRun(ctx, runID); err == nil {
		t.Fatal("GetRun: want error for canceled context")
	}
	if _, err := runStore.ListRuns(ctx, taskID, 10, 0, nil, "desc"); err == nil {
		t.Fatal("ListRuns: want error for canceled context")
	}
	if _, err := runStore.ListEarlierRuns(ctx, taskID, "other", 10, nil); err == nil {
		t.Fatal("ListEarlierRuns: want error for canceled context")
	}
	if _, err := runStore.GetRunSummary(ctx, runID); err == nil {
		t.Fatal("GetRunSummary: want error for canceled context")
	}
	if _, err := runStore.GetLogPage(ctx, runID, 10, 0, "asc", ""); err == nil {
		t.Fatal("GetLogPage: want error for canceled context")
	}
	if _, err := runStore.SearchLogs(ctx, runID, "hi", 10, 0); err == nil {
		t.Fatal("SearchLogs: want error for canceled context")
	}
	if _, err := runStore.GetLatestLog(ctx, runID); err == nil {
		t.Fatal("GetLatestLog: want error for canceled context")
	}
}
func TestListTasksStatusFilterUsesTheLatestRunAndKeepsResults(t *testing.T) {
	store, err := NewTaskStore(filepath.Join(t.TempDir(), "tasks.db"))
	if err != nil {
		t.Fatal(err)
	}
	mk := func(title string, schedule *string) string {
		id, err := store.CreateTask(TaskDTO{Title: strPtr(title), Instruction: title, Schedule: schedule, TimeoutMinutes: 5})
		if err != nil {
			t.Fatal(err)
		}
		return id
	}
	sched := "0 9 * * *"
	done := mk("done", nil)
	failed := mk("failed", nil)
	pending := mk("pending", nil) // queued one-time, no run => pending
	scheduled := mk("scheduled", &sched)
	cancelled := mk("cancelled", nil)

	runStore, err := NewRunStore(store.Path)
	if err != nil {
		t.Fatal(err)
	}
	mkRun := func(taskID string, status RunStatus) {
		runID, err := runStore.CreateRun(taskID, nil)
		if err != nil {
			t.Fatal(err)
		}
		finished := "2026-01-01T00:00:00Z"
		result := string(status)
		if _, err := runStore.UpdateRun(runID, status, &result, &finished, Unfinished); err != nil {
			t.Fatal(err)
		}
		// A real run clears queued on start; reflect that so status derives from run.
		if err := store.DB.Model(&Task{}).Where("id = ?", taskID).Update("queued", false).Error; err != nil {
			t.Fatal(err)
		}
	}
	mkRun(done, RunSuccess)
	mkRun(failed, RunFailed)
	// cancelled: one-time, not queued, no runs -> cancelled
	if err := store.DB.Model(&Task{}).Where("id = ?", cancelled).Update("queued", false).Error; err != nil {
		t.Fatal(err)
	}
	_ = scheduled

	page, err := store.ListTasks(context.Background(), 50, 0, "", []TaskStatus{TaskSuccess}, nil, nil)
	if err != nil {
		t.Fatal(err)
	}
	if page.Total != 1 || len(page.Items) != 1 || page.Items[0].ID != done || page.Items[0].Status != TaskSuccess {
		t.Fatalf("success filter: total=%d items=%+v", page.Total, page.Items)
	}

	page, err = store.ListTasks(context.Background(), 50, 0, "", []TaskStatus{TaskFailed, TaskPending}, nil, nil)
	if err != nil {
		t.Fatal(err)
	}
	if page.Total != 2 {
		t.Fatalf("failed+pending total=%d", page.Total)
	}
	got := map[string]TaskStatus{}
	for _, it := range page.Items {
		got[it.ID] = it.Status
	}
	if got[failed] != TaskFailed || got[pending] != TaskPending {
		t.Fatalf("got=%v", got)
	}

	// no-filter still works
	all, err := store.ListTasks(context.Background(), 50, 0, "", nil, nil, nil)
	if err != nil {
		t.Fatal(err)
	}
	if all.Total < 5 {
		t.Fatalf("all total=%d", all.Total)
	}
	// a never-run scheduled task keeps scheduled status
	for _, it := range all.Items {
		if it.ID == scheduled && it.Status != TaskScheduled {
			t.Fatalf("scheduled task status=%s", it.Status)
		}
	}

	_ = cancelled
}

func BenchmarkListTasksStatusFilter(b *testing.B) {
	store, err := NewTaskStore(filepath.Join(b.TempDir(), "tasks.db"))
	if err != nil {
		b.Fatal(err)
	}
	runStore, err := NewRunStore(store.Path)
	if err != nil {
		b.Fatal(err)
	}
	sched := "0 9 * * *"
	statuses := []RunStatus{RunSuccess, RunFailed, RunCancelled}
	for i := 0; i < 200; i++ {
		var schedule *string
		if i%3 == 0 {
			schedule = &sched
		}
		id, err := store.CreateTask(TaskDTO{Title: strPtr("t"), Instruction: "i", Schedule: schedule, TimeoutMinutes: 5})
		if err != nil {
			b.Fatal(err)
		}
		// add a couple runs, last determines status
		for j := 0; j < 3; j++ {
			runID, err := runStore.CreateRun(id, nil)
			if err != nil {
				b.Fatal(err)
			}
			finished := "2026-01-01T00:00:00Z"
			st := statuses[(i+j)%len(statuses)]
			res := string(st)
			if _, err := runStore.UpdateRun(runID, st, &res, &finished, Unfinished); err != nil {
				b.Fatal(err)
			}
		}
		if err := store.DB.Model(&Task{}).Where("id = ?", id).Update("queued", false).Error; err != nil {
			b.Fatal(err)
		}
	}
	b.ResetTimer()
	for n := 0; n < b.N; n++ {
		if _, err := store.ListTasks(context.Background(), 50, 0, "", []TaskStatus{TaskSuccess}, nil, nil); err != nil {
			b.Fatal(err)
		}
	}
}

func BenchmarkListTasksNoFilter(b *testing.B) {
	store, err := NewTaskStore(filepath.Join(b.TempDir(), "tasks.db"))
	if err != nil {
		b.Fatal(err)
	}
	runStore, err := NewRunStore(store.Path)
	if err != nil {
		b.Fatal(err)
	}
	statuses := []RunStatus{RunSuccess, RunFailed}
	for i := 0; i < 200; i++ {
		id, err := store.CreateTask(TaskDTO{Title: strPtr("t"), Instruction: "i", TimeoutMinutes: 5})
		if err != nil {
			b.Fatal(err)
		}
		runID, err := runStore.CreateRun(id, nil)
		if err != nil {
			b.Fatal(err)
		}
		finished := "2026-01-01T00:00:00Z"
		st := statuses[i%len(statuses)]
		res := string(st)
		if _, err := runStore.UpdateRun(runID, st, &res, &finished, Unfinished); err != nil {
			b.Fatal(err)
		}
		if err := store.DB.Model(&Task{}).Where("id = ?", id).Update("queued", false).Error; err != nil {
			b.Fatal(err)
		}
	}
	b.ResetTimer()
	for n := 0; n < b.N; n++ {
		if _, err := store.ListTasks(context.Background(), 50, 0, "", nil, nil, nil); err != nil {
			b.Fatal(err)
		}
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
	task, err := store.GetTask(context.Background(), taskID)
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
	task, err = store.GetTask(context.Background(), taskID)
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
	task, err := store.GetTask(context.Background(), taskID)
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
	task, err = store.GetTask(context.Background(), taskID)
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
	task, err := store.GetTask(context.Background(), taskID)
	if err != nil || task.Status != TaskPending || !task.Queued {
		t.Fatalf("before disable: %+v, %v", task, err)
	}

	disabled := true
	changed, err := store.UpdateTask(taskID, TaskDTO{Instruction: "Daily", Schedule: &schedule, TimeoutMinutes: 5, Disabled: &disabled})
	if err != nil || !changed {
		t.Fatalf("update = %v, %v", changed, err)
	}
	task, err = store.GetTask(context.Background(), taskID)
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
	task, err := store.GetTask(context.Background(), taskID)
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
	task, err := store.GetTask(context.Background(), taskID)
	if err != nil || task.Status != TaskScheduled || task.Queued {
		t.Fatalf("before update: %+v, %v", task, err)
	}

	changed, err := store.UpdateTask(taskID, TaskDTO{Instruction: "Daily", Schedule: nil, TimeoutMinutes: 5})
	if err != nil || !changed {
		t.Fatalf("update = %v, %v", changed, err)
	}
	task, err = store.GetTask(context.Background(), taskID)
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
	task, err := store.GetTask(context.Background(), taskID)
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
	task, err := store.GetTask(context.Background(), taskID)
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
	task, err := store.GetTask(context.Background(), taskID)
	if err != nil || task.Status != TaskPending || !task.Queued {
		t.Fatalf("before update: %+v, %v", task, err)
	}

	schedule := "0 9 * * *"
	changed, err := store.UpdateTask(taskID, TaskDTO{Instruction: "Once", Schedule: &schedule, TimeoutMinutes: 5})
	if err != nil || !changed {
		t.Fatalf("update = %v, %v", changed, err)
	}
	task, err = store.GetTask(context.Background(), taskID)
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
	task, err := store.GetTask(context.Background(), taskID)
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
	task, err = store.GetTask(context.Background(), taskID)
	if err != nil {
		t.Fatal(err)
	}
	if task.Timezone == nil || *task.Timezone != "UTC" || task.NextRunAt == nil {
		t.Fatalf("updated task = %+v", task)
	}
}

func TestListTasksHasTheLatestRunStart(t *testing.T) {
	store, err := NewTaskStore(filepath.Join(t.TempDir(), "tasks.db"))
	if err != nil {
		t.Fatal(err)
	}
	ran, err := store.CreateTask(TaskDTO{Title: strPtr("ran"), Instruction: "ran", TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}
	if _, err := store.CreateTask(TaskDTO{Title: strPtr("new"), Instruction: "new", TimeoutMinutes: 5}); err != nil {
		t.Fatal(err)
	}
	runStore, err := NewRunStore(store.Path)
	if err != nil {
		t.Fatal(err)
	}
	runID, err := runStore.CreateRun(ran, nil)
	if err != nil {
		t.Fatal(err)
	}
	var started string
	if err := store.DB.Model(&Run{}).Select("started_at").Where("id = ?", runID).Scan(&started).Error; err != nil {
		t.Fatal(err)
	}

	page, err := store.ListTasks(context.Background(), 50, 0, "", nil, nil, nil)
	if err != nil {
		t.Fatal(err)
	}
	for _, task := range page.Items {
		switch task.ID {
		case ran:
			if task.LastRunAt == nil || *task.LastRunAt != started {
				t.Fatalf("ran: last_run_at=%v, want %s", task.LastRunAt, started)
			}
		default:
			if task.LastRunAt != nil {
				t.Fatalf("new: last_run_at=%v, want nil", *task.LastRunAt)
			}
		}
	}
}

func TestToTaskKeepsTheLastRun(t *testing.T) {
	started := "2026-12-10T09:00:00.000000+00:00"
	if got := toTask(TaskWithStatus{LastRunAt: &started}).LastRunAt; got == nil || *got != started {
		t.Fatalf("last_run_at = %v, want %s", got, started)
	}
}
