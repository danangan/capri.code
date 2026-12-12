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
	created := CreateChatTools(nil, 1024, nil, nil, nil, &tasks.TaskTools{TaskService: service}, &tasks.TaskDiscoveryTools{TaskService: service})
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
	for _, tool := range CreateChatTools(nil, 1024, nil, nil, nil, nil, nil) {
		switch tool.Definition.Function.Name {
		case "create_task", "edit_task", "list_tasks", "get_task", "list_task_runs", "get_task_run", "get_task_run_logs", "search_task_run_logs":
			t.Fatalf("a chat without a task service still has %s", tool.Definition.Function.Name)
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

// A chat reads the tasks it sets up: it can list them, read one and its runs, and page a
// run's logs, but none of the tools changes anything.
func TestChatToolsDiscoverTasksReadOnly(t *testing.T) {
	byName, service := newTaskToolFixture(t)
	for _, name := range []string{"list_tasks", "get_task", "list_task_runs", "get_task_run", "get_task_run_logs", "search_task_run_logs"} {
		if _, ok := byName[name]; !ok {
			t.Fatalf("the chat has no %s tool", name)
		}
	}
	created, err := byName["create_task"].Run(context.Background(), nil, map[string]any{
		"instruction": "Bump the patch versions", "model": "gpt-5", "title": "Patch",
	})
	if err != nil {
		t.Fatal(err)
	}
	taskID := between(t, created, `"id":"`, `"`)
	listed, err := byName["list_tasks"].Run(context.Background(), nil, map[string]any{"search": "Patch"})
	if err != nil || !strings.Contains(listed, taskID) {
		t.Fatalf("list_tasks = %q, %v", listed, err)
	}
	got, err := byName["get_task"].Run(context.Background(), nil, map[string]any{"task_id": taskID})
	if err != nil || !strings.Contains(got, taskID) {
		t.Fatalf("get_task = %q, %v", got, err)
	}
	runs, err := byName["list_task_runs"].Run(context.Background(), nil, map[string]any{"task_id": taskID})
	if err != nil || !strings.Contains(runs, "No runs found") {
		t.Fatalf("list_task_runs = %q, %v", runs, err)
	}
	for _, name := range []string{"get_task_run", "get_task_run_logs", "search_task_run_logs"} {
		if _, err := byName[name].Run(context.Background(), nil, map[string]any{}); err == nil ||
			!strings.Contains(err.Error(), "run_id") {
			t.Fatalf("%s: err = %v, want the run_id", name, err)
		}
	}
	if _, err := byName["search_task_run_logs"].Run(context.Background(), nil, map[string]any{"run_id": "x"}); err == nil ||
		!strings.Contains(err.Error(), "text") {
		t.Fatalf("search_task_run_logs without text: err = %v, want the text", err)
	}
	if _, err := service.GetTask(context.Background(), taskID); err != nil {
		t.Fatalf("the task is gone: %v", err)
	}
	tasks, err := service.ListTasks(context.Background(), 10, 0, "", nil, nil, nil)
	if err != nil || tasks.Total != 1 {
		t.Fatalf("tasks = %+v, %v; want the one task, since reading changes nothing", tasks, err)
	}
}

// A chat with the read tools is told about them, and one without them isn't.
func TestChatPromptNamesTheDiscoveryTools(t *testing.T) {
	byName, _ := newTaskToolFixture(t)
	bindings := make([]agent.ToolBinding, 0, len(byName))
	for _, tool := range byName {
		bindings = append(bindings, tool)
	}
	if !agent.HasTaskDiscoveryTools(bindings) {
		t.Fatal("list_tasks isn't recognized")
	}
	if agent.HasTaskDiscoveryTools(CreateTools(nil, 1024, nil, nil, nil)) {
		t.Fatal("a chat's plain tools are recognized as the discovery tools")
	}
	for _, name := range []string{"list_tasks", "get_task", "list_task_runs", "get_task_run", "get_task_run_logs", "search_task_run_logs"} {
		if !strings.Contains(agent.TaskDiscoveryPrompt, name) {
			t.Fatalf("the prompt doesn't mention %s:\n%s", name, agent.TaskDiscoveryPrompt)
		}
	}
}
