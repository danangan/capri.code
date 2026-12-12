package tasks

import (
	"context"
	"errors"
	"path/filepath"
	"testing"
)

func TestLatestLogIsTheNewestOne(t *testing.T) {
	path := filepath.Join(t.TempDir(), "runs.db")
	taskStore, err := NewTaskStore(path)
	if err != nil {
		t.Fatal(err)
	}
	runStore, err := NewRunStore(path)
	if err != nil {
		t.Fatal(err)
	}
	taskID, err := taskStore.CreateTask(TaskDTO{Instruction: "Say hello", TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}
	runID, err := runStore.CreateRun(taskID, nil)
	if err != nil {
		t.Fatal(err)
	}

	latest, err := runStore.GetLatestLog(context.Background(), runID)
	if err != nil || latest != nil {
		t.Fatalf("latest before any log = %+v, %v", latest, err)
	}

	for _, content := range []string{"first", "second"} {
		if err := runStore.AddLog(runID, map[string]any{"type": "ai", "content": content}); err != nil {
			t.Fatal(err)
		}
	}
	latest, err = runStore.GetLatestLog(context.Background(), runID)
	if err != nil {
		t.Fatal(err)
	}
	if latest["content"] != "second" {
		t.Fatalf("latest = %+v, want the newest log", latest)
	}
	if latest["seq"] == nil {
		t.Fatalf("latest has no seq: %+v", latest)
	}
}

func TestLogPagesOldestFirstByDefault(t *testing.T) {
	path := filepath.Join(t.TempDir(), "runs.db")
	taskStore, err := NewTaskStore(path)
	if err != nil {
		t.Fatal(err)
	}
	runStore, err := NewRunStore(path)
	if err != nil {
		t.Fatal(err)
	}
	taskID, err := taskStore.CreateTask(TaskDTO{Instruction: "Say hello", TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}
	runID, err := runStore.CreateRun(taskID, nil)
	if err != nil {
		t.Fatal(err)
	}
	for _, content := range []string{"first", "second", "third"} {
		if err := runStore.AddLog(runID, map[string]any{"type": "ai", "content": content}); err != nil {
			t.Fatal(err)
		}
	}

	page, err := runStore.GetLogPage(context.Background(), runID, 2, 0, "asc", "")
	if err != nil {
		t.Fatal(err)
	}
	if page.Total != 3 || len(page.Items) != 2 {
		t.Fatalf("page = %d of %d, want 2 of 3", len(page.Items), page.Total)
	}
	if page.Items[0]["content"] != "first" || page.Items[1]["content"] != "second" {
		t.Fatalf("page = %+v, want the two oldest", page.Items)
	}

	last, err := runStore.GetLogPage(context.Background(), runID, 2, 2, "asc", "")
	if err != nil {
		t.Fatal(err)
	}
	if len(last.Items) != 1 || last.Items[0]["content"] != "third" {
		t.Fatalf("last page = %+v, want only the newest", last.Items)
	}

	newest, err := runStore.GetLogPage(context.Background(), runID, 1, 0, "desc", "")
	if err != nil {
		t.Fatal(err)
	}
	if len(newest.Items) != 1 || newest.Items[0]["content"] != "third" || newest.Total != 3 {
		t.Fatalf("order=desc = %+v (%d total), want the newest first", newest.Items, newest.Total)
	}

	// Another run's logs aren't included
	otherTaskID, err := taskStore.CreateTask(TaskDTO{Instruction: "Say goodbye", TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}
	otherRunID, err := runStore.CreateRun(otherTaskID, nil)
	if err != nil {
		t.Fatal(err)
	}
	empty, err := runStore.GetLogPage(context.Background(), otherRunID, 10, 0, "asc", "")
	if err != nil {
		t.Fatal(err)
	}
	if empty.Total != 0 || len(empty.Items) != 0 {
		t.Fatalf("another run's logs = %+v, want none", empty.Items)
	}

	matched, err := runStore.GetLogPage(context.Background(), runID, 10, 0, "asc", "SEC")
	if err != nil {
		t.Fatal(err)
	}
	if matched.Total != 1 || len(matched.Items) != 1 || matched.Items[0]["content"] != "second" {
		t.Fatalf("search = %+v (%d total), want only the matching log", matched.Items, matched.Total)
	}

	none, err := runStore.GetLogPage(context.Background(), runID, 10, 0, "asc", "missing")
	if err != nil {
		t.Fatal(err)
	}
	if none.Total != 0 || len(none.Items) != 0 {
		t.Fatalf("missing search = %+v, want none", none.Items)
	}

	// A whitespace-only search is treated as no search.
	whitespace, err := runStore.GetLogPage(context.Background(), runID, 10, 0, "asc", "   ")
	if err != nil {
		t.Fatal(err)
	}
	if whitespace.Total != 3 || len(whitespace.Items) != 3 {
		t.Fatalf("whitespace search = %+v (%d total), want the unfiltered page", whitespace.Items, whitespace.Total)
	}
	if whitespace.Items[0]["content"] != "first" || whitespace.Items[2]["content"] != "third" {
		t.Fatalf("whitespace search items = %+v, want all logs in order", whitespace.Items)
	}
}

func TestRunKeepsItsModelWhenTheTaskChanges(t *testing.T) {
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
	service.ContextWindow = func(model string) int {
		return map[string]int{"first-model": 100000, "second-model": 200000}[model]
	}
	firstModel := "first-model"
	taskID, err := service.CreateTask(TaskDTO{Instruction: "Do it", Model: &firstModel, TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}
	run, err := service.StartNextRun()
	if err != nil || run == nil {
		t.Fatalf("start = %v, %v", run, err)
	}
	if interrupted, err := runStore.InterruptRun(run.ID); err != nil || !interrupted {
		t.Fatalf("interrupt = %v, %v", interrupted, err)
	}

	secondModel := "second-model"
	if _, err := service.UpdateTask(context.Background(), taskID, TaskDTO{Instruction: "Do it", Model: &secondModel, TimeoutMinutes: 5}); err != nil {
		t.Fatal(err)
	}
	resumed, err := service.StartNextRun()
	if err != nil || resumed == nil {
		t.Fatalf("resume = %v, %v", resumed, err)
	}
	if resumed.Model == nil || *resumed.Model != firstModel {
		t.Fatalf("resumed model = %v, want %q", resumed.Model, firstModel)
	}
	current, err := service.GetRun(context.Background(), run.ID)
	if err != nil || current.Model == nil || *current.Model != firstModel {
		t.Fatalf("current run model = %v, %v", current, err)
	}
	page, err := service.ListRuns(context.Background(), taskID, 10, 0, nil, "desc")
	if err != nil || len(page.Items) != 1 {
		t.Fatalf("runs = %+v, %v", page, err)
	}
	if got := page.Items[0]; got.Model == nil || *got.Model != firstModel || got.ContextWindow != 100000 {
		t.Fatalf("stored run = %+v, want the first model and its context window", got)
	}

	if err := service.FinishRun(run.ID, RunSuccess, nil); err != nil {
		t.Fatal(err)
	}
	if retried, err := taskStore.RetryTask(taskID); err != nil || !retried {
		t.Fatalf("retry = %v, %v", retried, err)
	}
	next, err := service.StartNextRun()
	if err != nil || next == nil {
		t.Fatalf("next run = %v, %v", next, err)
	}
	if next.Model == nil || *next.Model != secondModel {
		t.Fatalf("next run model = %v, want %q", next.Model, secondModel)
	}
}

// TestRunDetailCarriesTheTaskAndItsContextWindow is what the run's own page reads: the
// run's facts, and the task it belongs to, which the run's id alone doesn't say.

func TestListEarlierRunsIncludesSummaryFields(t *testing.T) {
	path := filepath.Join(t.TempDir(), "runs.db")
	taskStore, err := NewTaskStore(path)
	if err != nil {
		t.Fatal(err)
	}
	runStore, err := NewRunStore(path)
	if err != nil {
		t.Fatal(err)
	}
	taskID, err := taskStore.CreateTask(TaskDTO{Instruction: "Do it", TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}
	model := "model-a"
	runID, err := runStore.CreateRun(taskID, &model)
	if err != nil {
		t.Fatal(err)
	}
	if err := runStore.AddUsage(runID, 120, 30, 150); err != nil {
		t.Fatal(err)
	}
	result := "Done.\n\nPR: https://github.com/o/r/pull/42\n\n```results\n[{\"title\":\"Pull request\",\"value\":\"https://github.com/o/r/pull/42\"}]\n```"
	finishedAt := "2026-01-01T00:00:00Z"
	updated, err := runStore.UpdateRun(runID, RunSuccess, &result, &finishedAt, Unfinished)
	if err != nil || !updated {
		t.Fatalf("update = %v, %v", updated, err)
	}

	// The current run is excluded.
	currentID, err := runStore.CreateRun(taskID, nil)
	if err != nil {
		t.Fatal(err)
	}

	runs, err := runStore.ListEarlierRuns(context.Background(), taskID, currentID, 10, nil)
	if err != nil {
		t.Fatal(err)
	}
	if len(runs) != 1 {
		t.Fatalf("runs = %+v, want 1 earlier run", runs)
	}
	got := runs[0]
	if got.ID != runID {
		t.Fatalf("id = %q, want %q", got.ID, runID)
	}
	if got.InputTokens != 120 || got.OutputTokens != 30 || got.ContextTokens != 150 {
		t.Fatalf("tokens = in:%d out:%d ctx:%d, want 120/30/150", got.InputTokens, got.OutputTokens, got.ContextTokens)
	}
	if got.Model == nil || *got.Model != model {
		t.Fatalf("model = %v, want %q", got.Model, model)
	}
	if got.PRURL == nil || *got.PRURL != "https://github.com/o/r/pull/42" {
		t.Fatalf("pr_url = %v, want parsed PR URL", got.PRURL)
	}
	if len(got.Results) != 1 || got.Results[0].Title != "Pull request" || got.Results[0].Value != "https://github.com/o/r/pull/42" {
		t.Fatalf("results = %+v, want parsed results", got.Results)
	}

	// Status filter still works.
	success := RunSuccess
	filtered, err := runStore.ListEarlierRuns(context.Background(), taskID, currentID, 10, &success)
	if err != nil || len(filtered) != 1 {
		t.Fatalf("filtered = %+v, %v", filtered, err)
	}
	failed := RunFailed
	none, err := runStore.ListEarlierRuns(context.Background(), taskID, currentID, 10, &failed)
	if err != nil || len(none) != 0 {
		t.Fatalf("failed filter = %+v, %v", none, err)
	}
}
func TestRunDetailCarriesTheTaskAndItsContextWindow(t *testing.T) {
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
	service.ContextWindow = func(string) int { return 32768 }
	model, title := "m", "A title"
	taskID, err := service.CreateTask(TaskDTO{
		Instruction: "Do it", Title: &title, Model: &model, TimeoutMinutes: 5,
	})
	if err != nil {
		t.Fatal(err)
	}
	runID, err := runStore.CreateRun(taskID, &model)
	if err != nil {
		t.Fatal(err)
	}
	if err := service.AddUsage(runID, 100, 10, 110); err != nil {
		t.Fatal(err)
	}
	result := "Done.\n\n```results\n[{\"title\":\"Pull request\",\"value\":\"https://github.com/o/r/pull/1\"}]\n```"
	if err := service.FinishRun(runID, RunSuccess, &result); err != nil {
		t.Fatal(err)
	}

	detail, err := service.GetRunDetail(context.Background(), runID)
	if err != nil || detail == nil {
		t.Fatalf("detail = %+v, %v", detail, err)
	}
	if detail.ID != runID || detail.Status != RunSuccess || detail.InputTokens != 100 {
		t.Errorf("run = %+v", detail.RunSummary)
	}
	if detail.ContextWindow != 32768 {
		t.Errorf("context window = %d, want the model's", detail.ContextWindow)
	}
	// The page shows the parsed outcomes, so the API gives it them
	if len(detail.Results) != 1 || detail.PRURL == nil {
		t.Errorf("results = %+v, pr = %v", detail.Results, detail.PRURL)
	}
	if detail.Task.ID != taskID || detail.Task.Title == nil || *detail.Task.Title != title {
		t.Errorf("task = %+v, want task %q", detail.Task, taskID)
	}

	var missing *RunNotFoundError
	if _, err := service.GetRunDetail(context.Background(), "missing"); err == nil {
		t.Fatal("a missing run had a detail")
	} else if !errors.As(err, &missing) {
		t.Fatalf("err = %v, want RunNotFoundError", err)
	}
}
