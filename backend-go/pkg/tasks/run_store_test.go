package tasks

import (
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
	runID, err := runStore.CreateRun(taskID)
	if err != nil {
		t.Fatal(err)
	}

	latest, err := runStore.GetLatestLog(runID)
	if err != nil || latest != nil {
		t.Fatalf("latest before any log = %+v, %v", latest, err)
	}

	for _, content := range []string{"first", "second"} {
		if err := runStore.AddLog(runID, map[string]any{"type": "ai", "content": content}); err != nil {
			t.Fatal(err)
		}
	}
	latest, err = runStore.GetLatestLog(runID)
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
	runID, err := runStore.CreateRun(taskID)
	if err != nil {
		t.Fatal(err)
	}
	for _, content := range []string{"first", "second", "third"} {
		if err := runStore.AddLog(runID, map[string]any{"type": "ai", "content": content}); err != nil {
			t.Fatal(err)
		}
	}

	page, err := runStore.GetLogPage(runID, 2, 0, "asc")
	if err != nil {
		t.Fatal(err)
	}
	if page.Total != 3 || len(page.Items) != 2 {
		t.Fatalf("page = %d of %d, want 2 of 3", len(page.Items), page.Total)
	}
	if page.Items[0]["content"] != "first" || page.Items[1]["content"] != "second" {
		t.Fatalf("page = %+v, want the two oldest", page.Items)
	}

	last, err := runStore.GetLogPage(runID, 2, 2, "asc")
	if err != nil {
		t.Fatal(err)
	}
	if len(last.Items) != 1 || last.Items[0]["content"] != "third" {
		t.Fatalf("last page = %+v, want only the newest", last.Items)
	}

	newest, err := runStore.GetLogPage(runID, 1, 0, "desc")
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
	otherRunID, err := runStore.CreateRun(otherTaskID)
	if err != nil {
		t.Fatal(err)
	}
	empty, err := runStore.GetLogPage(otherRunID, 10, 0, "asc")
	if err != nil {
		t.Fatal(err)
	}
	if empty.Total != 0 || len(empty.Items) != 0 {
		t.Fatalf("another run's logs = %+v, want none", empty.Items)
	}
}
