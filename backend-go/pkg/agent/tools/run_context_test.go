package tools

import (
	"context"
	"path/filepath"
	"strings"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/tasks"
)

func runToolsFixture(t *testing.T) []agent.ToolBinding {
	t.Helper()
	path := filepath.Join(t.TempDir(), "runs.db")
	taskStore, err := tasks.NewTaskStore(path)
	if err != nil {
		t.Fatal(err)
	}
	runStore, err := tasks.NewRunStore(path)
	if err != nil {
		t.Fatal(err)
	}
	service := tasks.NewTaskService(taskStore, runStore)
	taskID, err := service.CreateTask(tasks.TaskDTO{Instruction: "Say hello", TimeoutMinutes: 5})
	if err != nil {
		t.Fatal(err)
	}
	runID, err := runStore.CreateRun(taskID, nil)
	if err != nil {
		t.Fatal(err)
	}
	return RunContextToolBindings(&tasks.RunContextTools{TaskService: service, RunID: runID})
}

// The agent finds the tools by the names the prompt uses.
func TestRunContextToolsAreBound(t *testing.T) {
	created := runToolsFixture(t)
	byName := map[string]agent.ToolBinding{}
	for _, tool := range created {
		byName[tool.Definition.Function.Name] = tool
	}
	for _, name := range []string{"get_current_run", "get_previous_runs", "get_run_detail"} {
		if _, ok := byName[name]; !ok {
			t.Fatalf("%s isn't there", name)
		}
	}
	current, err := byName["get_current_run"].Run(context.Background(), nil, map[string]any{})
	if err != nil || !strings.Contains(current, "run_id") {
		t.Fatalf("get_current_run = %q, %v", current, err)
	}
	previous, err := byName["get_previous_runs"].Run(context.Background(), nil, map[string]any{})
	if err != nil || !strings.Contains(previous, "first run") {
		t.Fatalf("get_previous_runs = %q, %v", previous, err)
	}
	detail, err := byName["get_run_detail"].Run(context.Background(), nil, map[string]any{"id": "no-such-run"})
	if err == nil || detail != "" {
		t.Fatalf("get_run_detail read a missing run: %q, %v", detail, err)
	}
}

// A chat has no run, so it gets none of them.
func TestChatToolsHaveNoRunContextTools(t *testing.T) {
	created := CreateTools(nil, 1024, nil, nil, nil)
	for _, tool := range created {
		switch tool.Definition.Function.Name {
		case "get_current_run", "get_previous_runs", "get_run_detail":
			t.Fatalf("%s is a chat tool", tool.Definition.Function.Name)
		}
	}
}

func TestTaskToolsAddTheRunContextTools(t *testing.T) {
	created := CreateTools(nil, 1024, nil, nil, nil)
	withRun := runToolsFixture(t)
	taskTools := CreateTaskTools(nil, 1024, nil, nil, nil, &tasks.RunContextTools{}, nil)
	if len(taskTools) != len(created)+len(withRun) {
		t.Fatalf("task tools = %d, chat tools = %d, run tools = %d", len(taskTools), len(created), len(withRun))
	}
}
