package tools

import (
	"context"
	"path/filepath"
	"strings"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/tasks"
)

func newTaskToolFixture(t *testing.T) (map[string]agent.ToolBinding, *tasks.TaskService) {
	t.Helper()
	path := filepath.Join(t.TempDir(), "tasks.db")
	taskStore, err := tasks.NewTaskStore(path)
	if err != nil {
		t.Fatal(err)
	}
	runStore, err := tasks.NewRunStore(path)
	if err != nil {
		t.Fatal(err)
	}
	service := tasks.NewTaskService(taskStore, runStore)
	created := CreateChatTools(nil, 1024, nil, nil, nil, &tasks.TaskTools{TaskService: service})
	byName := map[string]agent.ToolBinding{}
	for _, tool := range created {
		byName[tool.Definition.Function.Name] = tool
	}
	return byName, service
}

func TestChatToolsCreateAndEditTasks(t *testing.T) {
	byName, _ := newTaskToolFixture(t)
	create, ok := byName["create_task"]
	if !ok {
		t.Fatal("the chat has no create_task tool")
	}
	edit, ok := byName["edit_task"]
	if !ok {
		t.Fatal("the chat has no edit_task tool")
	}
	if !create.NeedsConfirmation {
		t.Fatal("create_task should need confirmation")
	}
	if !edit.NeedsConfirmation {
		t.Fatal("edit_task should need confirmation")
	}
	created, err := create.Run(context.Background(), nil, map[string]any{
		"instruction": "Bump the patch versions", "model": "gpt-5",
		"repos": []any{"owner/repo"}, "title": "Patch", "timeout_minutes": float64(20),
	})
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(created, `"title":"Patch"`) {
		t.Fatalf("create returned %q, want the new task's title", created)
	}
	taskID := between(t, created, `"id":"`, `"`)
	updated, err := edit.Run(context.Background(), nil, map[string]any{
		"task_id": taskID, "instruction": "Bump the minor versions",
	})
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(updated, "Bump the minor versions") || !strings.Contains(updated, `"title":"Patch"`) {
		t.Fatalf("edit returned %q", updated)
	}
}

func TestCreateTaskToolNeedsAnInstructionAndAModel(t *testing.T) {
	byName, _ := newTaskToolFixture(t)
	create := byName["create_task"]
	if _, err := create.Run(context.Background(), nil, map[string]any{"model": "gpt-5"}); err == nil {
		t.Fatal("a task without an instruction was created")
	}
	if _, err := create.Run(context.Background(), nil, map[string]any{"instruction": "Do it"}); err == nil {
		t.Fatal("a task without a model was created")
	}
}

func TestEditTaskToolNeedsATaskID(t *testing.T) {
	byName, _ := newTaskToolFixture(t)
	if _, err := byName["edit_task"].Run(context.Background(), nil, map[string]any{"instruction": "Do it"}); err == nil ||
		!strings.Contains(err.Error(), "task_id") {
		t.Fatalf("err = %v, want the task_id", err)
	}
}

// A chat without a task service has neither tool, and its prompt doesn't name them.
func TestTaskToolsAreOnlyThereWithATaskService(t *testing.T) {
	for _, tool := range CreateChatTools(nil, 1024, nil, nil, nil, nil) {
		switch tool.Definition.Function.Name {
		case "create_task", "edit_task":
			t.Fatal("a chat without a task service still has the task tools")
		}
	}
	withTools, _ := newTaskToolFixture(t)
	bindings := make([]agent.ToolBinding, 0, len(withTools))
	for _, tool := range withTools {
		bindings = append(bindings, tool)
	}
	if !agent.HasTaskTools(bindings) {
		t.Fatal("create_task isn't recognized")
	}
	if agent.HasTaskTools(CreateTools(nil, 1024, nil, nil, nil)) {
		t.Fatal("a chat's plain tools are recognized as the task tools")
	}
}

// A task run isn't offered the tools, since it edits nothing while it works.
func TestTaskRunsDontGetTheTaskTools(t *testing.T) {
	toolList := CreateTaskTools(nil, 1024, nil, nil, nil, nil, nil)
	for _, tool := range toolList {
		switch tool.Definition.Function.Name {
		case "create_task", "edit_task":
			t.Fatal("a task run has the task tools")
		}
	}
}

func between(t *testing.T, text, start, end string) string {
	t.Helper()
	_, rest, ok := strings.Cut(text, start)
	if !ok {
		t.Fatalf("%q doesn't have %q", text, start)
	}
	value, _, ok := strings.Cut(rest, end)
	if !ok {
		t.Fatalf("%q doesn't have %q", text, end)
	}
	return value
}
