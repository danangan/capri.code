package tasks

import (
	"context"
	"encoding/json"
	"path/filepath"
	"strings"
	"testing"
)

// newRunContextTask is a new task, with no runs.
func newRunContextTask(t *testing.T) (*TaskService, string) {
	t.Helper()
	path := filepath.Join(t.TempDir(), "runs.db")
	taskStore, err := NewTaskStore(path)
	if err != nil {
		t.Fatal(err)
	}
	runStore, err := NewRunStore(path)
	if err != nil {
		t.Fatal(err)
	}
	service := NewTaskService(taskStore, runStore)
	taskID, err := service.CreateTask(TaskDTO{Instruction: "Say hello", TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}
	return service, taskID
}

// startRun adds the unfinished run the tools read as the current one, which a task can
// only have one of.
func startRun(t *testing.T, service *TaskService, taskID string) *RunContextTools {
	t.Helper()
	runID, err := service.RunStore.CreateRun(taskID, nil)
	if err != nil {
		t.Fatal(err)
	}
	return &RunContextTools{TaskService: service, RunID: runID}
}

// The agent needs its own IDs to look up anything, and the tools can't need a sandbox.
func TestCurrentRunNamesTheRunAndItsTask(t *testing.T) {
	service, taskID := newRunContextTask(t)
	runTools := startRun(t, service, taskID)
	got, err := runTools.Current(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	var detail map[string]any
	if err := json.Unmarshal([]byte(got), &detail); err != nil {
		t.Fatalf("%q isn't JSON: %v", got, err)
	}
	if detail["run_id"] != runTools.RunID || detail["task_id"] != taskID {
		t.Fatalf("current = %+v", detail)
	}
	if detail["status"] != string(RunRunning) {
		t.Fatalf("status = %v", detail["status"])
	}
	if detail["started_at"] == nil || detail["elapsed"] == nil {
		t.Fatalf("current has no times: %+v", detail)
	}
	_ = service
}

// Another task's run stays unreadable, and the refusal says why.
func TestRunDetailRefusesAnotherTasksRun(t *testing.T) {
	service, taskID := newRunContextTask(t)
	otherTaskID, err := service.CreateTask(TaskDTO{Instruction: "Other", TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}
	otherRunID, err := service.RunStore.CreateRun(otherTaskID, nil)
	if err != nil {
		t.Fatal(err)
	}
	runTools := startRun(t, service, taskID)
	got, err := runTools.Detail(context.Background(), otherRunID)
	if err == nil {
		t.Fatalf("read another task's run: %q", got)
	}
	if !strings.Contains(err.Error(), "isn't this task's") {
		t.Fatalf("refusal = %q", err)
	}
}

// Newest first, and never the run reading it.
func TestPreviousRunsAreNewestFirstAndLeaveOutTheCurrentOne(t *testing.T) {
	service, taskID := newRunContextTask(t)
	earlier := []string{}
	for i := 0; i < 3; i++ {
		runID, err := service.RunStore.CreateRun(taskID, nil)
		if err != nil {
			t.Fatal(err)
		}
		earlier = append(earlier, runID)
		if err := service.FinishRun(runID, RunSuccess, nil); err != nil {
			t.Fatal(err)
		}
	}
	runTools := startRun(t, service, taskID)

	got, err := runTools.Previous(context.Background(), 0, "")
	if err != nil {
		t.Fatal(err)
	}
	positions := make([]int, 0, len(earlier))
	for _, runID := range earlier {
		position := strings.Index(got, runID)
		if position < 0 {
			t.Fatalf("run %s isn't listed:\n%s", runID, got)
		}
		positions = append(positions, position)
	}
	// earlier[2] was created last, so it's the newest and comes first
	if !(positions[2] < positions[1] && positions[1] < positions[0]) {
		t.Fatalf("not newest first:\n%s", got)
	}
	if strings.Contains(got, runTools.RunID) {
		t.Fatalf("the current run is listed:\n%s", got)
	}
	if !strings.Contains(got, string(RunSuccess)) {
		t.Fatalf("a finished run's status is missing:\n%s", got)
	}
}

func TestPreviousRunsFiltersAndLimits(t *testing.T) {
	service, taskID := newRunContextTask(t)
	successful, err := service.RunStore.CreateRun(taskID, nil)
	if err != nil {
		t.Fatal(err)
	}
	if err := service.FinishRun(successful, RunSuccess, nil); err != nil {
		t.Fatal(err)
	}
	failed, err := service.RunStore.CreateRun(taskID, nil)
	if err != nil {
		t.Fatal(err)
	}
	result := "it broke"
	if err := service.FinishRun(failed, RunFailed, &result); err != nil {
		t.Fatal(err)
	}
	runTools := startRun(t, service, taskID)

	got, err := runTools.Previous(context.Background(), 0, string(RunFailed))
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(got, failed) || strings.Contains(got, successful) {
		t.Fatalf("status filter = %q", got)
	}

	limited, err := runTools.Previous(context.Background(), 1, "")
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(limited, failed) || strings.Contains(limited, successful) {
		t.Fatalf("limit = %q", limited)
	}

	if _, err := runTools.Previous(context.Background(), 0, "nonsense"); err == nil {
		t.Fatal("an unknown status was accepted")
	}
}

func TestPreviousRunsSaysWhenThereAreNone(t *testing.T) {
	service, taskID := newRunContextTask(t)
	runTools := startRun(t, service, taskID)
	got, err := runTools.Previous(context.Background(), 0, "")
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(got, "first run") {
		t.Fatalf("got %q", got)
	}
}

// The result is what an earlier run leaves for the next one to build on.
func TestRunDetailReturnsTheResultAndUsage(t *testing.T) {
	service, taskID := newRunContextTask(t)
	earlier, err := service.RunStore.CreateRun(taskID, nil)
	if err != nil {
		t.Fatal(err)
	}
	result := "Done: opened a pull request"
	if err := service.AddUsage(earlier, 314000, 4500, 21300); err != nil {
		t.Fatal(err)
	}
	if err := service.FinishRun(earlier, RunSuccess, &result); err != nil {
		t.Fatal(err)
	}
	runTools := startRun(t, service, taskID)

	got, err := runTools.Detail(context.Background(), earlier)
	if err != nil {
		t.Fatal(err)
	}
	var detail map[string]any
	if err := json.Unmarshal([]byte(got), &detail); err != nil {
		t.Fatalf("%q isn't JSON: %v", got, err)
	}
	if detail["result"] != result {
		t.Fatalf("result = %v", detail["result"])
	}
	if detail["status"] != string(RunSuccess) || detail["finished_at"] == nil {
		t.Fatalf("detail = %+v", detail)
	}
	if detail["input_tokens"] != float64(314000) || detail["output_tokens"] != float64(4500) {
		t.Fatalf("usage = %+v", detail)
	}
}

func TestRunDetailSaysWhenTheRunDoesNotExist(t *testing.T) {
	service, taskID := newRunContextTask(t)
	runTools := startRun(t, service, taskID)
	if _, err := runTools.Detail(context.Background(), "no-such-run"); err == nil {
		t.Fatal("a missing run was read")
	}
}

func TestRunContextRespectsCanceledContext(t *testing.T) {
	service, taskID := newRunContextTask(t)
	runTools := startRun(t, service, taskID)
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if _, err := runTools.Current(ctx); err == nil {
		t.Fatal("expected canceled context error")
	}
}

// A task with many runs can't fill the context window, whatever the agent asks for.
func TestPreviousRunsListsAtMostFifty(t *testing.T) {
	service, taskID := newRunContextTask(t)
	for i := 0; i < MaxRunContextRuns+2; i++ {
		runID, err := service.RunStore.CreateRun(taskID, nil)
		if err != nil {
			t.Fatal(err)
		}
		if err := service.FinishRun(runID, RunSuccess, nil); err != nil {
			t.Fatal(err)
		}
	}
	runTools := startRun(t, service, taskID)
	got, err := runTools.Previous(context.Background(), 500, "")
	if err != nil {
		t.Fatal(err)
	}
	lines := strings.Count(got, "\n- ")
	if lines != MaxRunContextRuns {
		t.Fatalf("listed %d runs, want %d", lines, MaxRunContextRuns)
	}
	// Without a limit, the default, not all of them
	byDefault, err := runTools.Previous(context.Background(), 0, "")
	if err != nil {
		t.Fatal(err)
	}
	if counted := strings.Count(byDefault, "\n- "); counted != DefaultMaxRunContextRuns {
		t.Fatalf("default list = %d runs, want %d", counted, DefaultMaxRunContextRuns)
	}
}
