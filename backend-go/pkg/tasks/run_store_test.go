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
