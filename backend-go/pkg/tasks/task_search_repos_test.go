package tasks

import (
	"context"
	"path/filepath"
	"testing"
)

// A task can name several repositories. Search matched only the first one
// (the `repo` column), so a task was missing from its own repo's search
// results (danangan/capri.code#164).
func TestListTasksSearchMatchesAnyConfiguredRepo(t *testing.T) {
	store, err := NewTaskStore(filepath.Join(t.TempDir(), "tasks.db"))
	if err != nil {
		t.Fatal(err)
	}
	first, second := "acme/one", "acme/two"
	if _, err := store.CreateTask(TaskDTO{Instruction: "Multi repo task", Repo: &first, Repos: []string{first, second}, TimeoutMinutes: 5}); err != nil {
		t.Fatal(err)
	}
	if _, err := store.CreateTask(TaskDTO{Instruction: "Other task", Repo: &first, TimeoutMinutes: 5}); err != nil {
		t.Fatal(err)
	}

	for _, search := range []string{"acme/one", "acme/two"} {
		page, err := store.ListTasks(context.Background(), 20, 0, search, nil, nil, nil)
		if err != nil {
			t.Fatalf("search %q: %v", search, err)
		}
		if len(page.Items) != 1 || page.Items[0].Instruction != "Multi repo task" {
			t.Errorf("search %q = %+v, want the multi-repo task only", search, page.Items)
		}
	}
}
