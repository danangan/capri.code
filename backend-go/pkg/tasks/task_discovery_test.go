package tasks

import (
	"context"
	"path/filepath"
	"strings"
	"testing"
)

func newDiscoveryFixture(t *testing.T) (*TaskService, *TaskDiscoveryTools, string, string) {
	t.Helper()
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
	taskA, err := service.CreateTask(TaskDTO{Instruction: "first task", TimeoutMinutes: 5, Title: ptr("Alpha")})
	if err != nil {
		t.Fatal(err)
	}
	taskB, err := service.CreateTask(TaskDTO{Instruction: "second task", TimeoutMinutes: 5, Title: ptr("Beta")})
	if err != nil {
		t.Fatal(err)
	}
	return service, &TaskDiscoveryTools{TaskService: service}, taskA, taskB
}

func ptr(s string) *string { return &s }

func TestTaskDiscoveryListsTasks(t *testing.T) {
	_, d, taskA, taskB := newDiscoveryFixture(t)
	got, err := d.ListTasks(context.Background(), "", "", nil, 0, 0)
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(got, taskA) || !strings.Contains(got, taskB) {
		t.Fatalf("missing tasks: %s", got)
	}
	if !strings.Contains(got, "Alpha") || !strings.Contains(got, "Beta") {
		t.Fatalf("missing titles: %s", got)
	}
}

func TestTaskDiscoveryGetTaskAndRunsAndLogs(t *testing.T) {
	service, d, taskA, _ := newDiscoveryFixture(t)
	got, err := d.GetTask(context.Background(), taskA)
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(got, "first task") || !strings.Contains(got, taskA) {
		t.Fatalf("get task = %s", got)
	}

	runID, err := service.RunStore.CreateRun(taskA, nil)
	if err != nil {
		t.Fatal(err)
	}
	if err := service.AddLog(runID, map[string]any{"type": "system", "content": "hello"}); err != nil {
		t.Fatal(err)
	}
	result := "done"
	if err := service.FinishRun(runID, RunSuccess, &result); err != nil {
		t.Fatal(err)
	}

	runs, err := d.ListTaskRuns(context.Background(), taskA, 0, 0, "", "")
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(runs, runID) || !strings.Contains(runs, "success") {
		t.Fatalf("runs = %s", runs)
	}

	run, err := d.GetTaskRun(context.Background(), runID)
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(run, "done") || !strings.Contains(run, taskA) {
		t.Fatalf("run detail = %s", run)
	}

	logs, err := d.GetTaskRunLogs(context.Background(), runID, 0, 0, "asc")
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(logs, "hello") || !strings.Contains(logs, runID) {
		t.Fatalf("logs = %s", logs)
	}
}

func TestTaskDiscoveryMissingRunErrors(t *testing.T) {
	_, d, _, _ := newDiscoveryFixture(t)
	if _, err := d.GetTaskRun(context.Background(), "nope"); err == nil {
		t.Fatal("expected error")
	}
	if _, err := d.GetTaskRunLogs(context.Background(), "nope", 0, 0, "asc"); err == nil {
		t.Fatal("expected error")
	}
}

func TestTaskDiscoveryRespectsCanceledContext(t *testing.T) {
	_, d, taskA, _ := newDiscoveryFixture(t)
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if _, err := d.GetTask(ctx, taskA); err == nil {
		t.Fatal("expected canceled context error")
	}
}

func TestTaskDiscoverySearchRunLogs(t *testing.T) {
	service, d, taskA, _ := newDiscoveryFixture(t)
	runID, err := service.RunStore.CreateRun(taskA, nil)
	if err != nil {
		t.Fatal(err)
	}
	for _, content := range []string{"first error", "second ok", "third ERROR"} {
		if err := service.AddLog(runID, map[string]any{"type": "system", "content": content}); err != nil {
			t.Fatal(err)
		}
	}
	got, err := d.SearchTaskRunLogs(context.Background(), runID, "error", 10, 0)
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(got, "first error") || !strings.Contains(got, "third ERROR") {
		t.Fatalf("search missing matches: %s", got)
	}
	if strings.Contains(got, "second ok") {
		t.Fatalf("search returned non-match: %s", got)
	}
	if !strings.Contains(got, `"total":2`) {
		t.Fatalf("search missing total: %s", got)
	}
	if !strings.Contains(got, `"query":"error"`) {
		t.Fatalf("search missing query: %s", got)
	}

	none, err := d.SearchTaskRunLogs(context.Background(), runID, "missing", 10, 0)
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(none, `"total":0`) {
		t.Fatalf("missing search = %s", none)
	}

	if _, err := d.SearchTaskRunLogs(context.Background(), runID, "", 10, 0); err == nil {
		t.Fatal("expected error for empty text")
	}
	if _, err := d.SearchTaskRunLogs(context.Background(), "nope", "x", 10, 0); err == nil {
		t.Fatal("expected error for missing run")
	}
}
