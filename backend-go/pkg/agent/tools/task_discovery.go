package tools

import (
	"context"
	"fmt"

	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/tasks"
)

// TaskDiscoveryToolBindings expose read-only tools for discovering the workspace's tasks,
// their runs, and logs. A task run and a chat both get them, and neither can change a
// task with them.
func TaskDiscoveryToolBindings(discovery *tasks.TaskDiscoveryTools) []agent.ToolBinding {
	return []agent.ToolBinding{
		{
			Definition: discovery.ListTasksDefinition(),
			Run: func(ctx context.Context, agentContext *agent.AgentContext, args map[string]any) (string, error) {
				return discovery.ListTasks(ctx, stringArg(args, "search"), stringArg(args, "status"), boolPtrArg(args, "scheduled"), intArg(args, "limit"), intArg(args, "offset"))
			},
		},
		{
			Definition: discovery.GetTaskDefinition(),
			Run: func(ctx context.Context, agentContext *agent.AgentContext, args map[string]any) (string, error) {
				taskID := stringArg(args, "task_id")
				if taskID == "" {
					return "", fmt.Errorf("give the task_id, from list_tasks")
				}
				return discovery.GetTask(ctx, taskID)
			},
		},
		{
			Definition: discovery.ListTaskRunsDefinition(),
			Run: func(ctx context.Context, agentContext *agent.AgentContext, args map[string]any) (string, error) {
				taskID := stringArg(args, "task_id")
				if taskID == "" {
					return "", fmt.Errorf("give the task_id, from list_tasks")
				}
				return discovery.ListTaskRuns(ctx, taskID, intArg(args, "limit"), intArg(args, "offset"), stringArg(args, "status"), stringArg(args, "order"))
			},
		},
		{
			Definition: discovery.GetTaskRunDefinition(),
			Run: func(ctx context.Context, agentContext *agent.AgentContext, args map[string]any) (string, error) {
				runID := stringArg(args, "run_id")
				if runID == "" {
					return "", fmt.Errorf("give the run_id, from list_task_runs")
				}
				return discovery.GetTaskRun(ctx, runID)
			},
		},
		{
			Definition: discovery.SearchTaskRunLogsDefinition(),
			Run: func(ctx context.Context, agentContext *agent.AgentContext, args map[string]any) (string, error) {
				runID := stringArg(args, "run_id")
				if runID == "" {
					return "", fmt.Errorf("give the run_id, from list_task_runs")
				}
				text := stringArg(args, "text")
				if text == "" {
					return "", fmt.Errorf("give the text to search for")
				}
				return discovery.SearchTaskRunLogs(ctx, runID, text, intArg(args, "limit"), intArg(args, "offset"))
			},
		},
		{
			Definition: discovery.GetTaskRunLogsDefinition(),
			Run: func(ctx context.Context, agentContext *agent.AgentContext, args map[string]any) (string, error) {
				runID := stringArg(args, "run_id")
				if runID == "" {
					return "", fmt.Errorf("give the run_id, from list_task_runs")
				}
				return discovery.GetTaskRunLogs(ctx, runID, intArg(args, "limit"), intArg(args, "offset"), stringArg(args, "order"))
			},
		},
	}
}

func intArg(args map[string]any, name string) int {
	switch typed := args[name].(type) {
	case float64:
		return int(typed)
	case int:
		return typed
	case string:
		if parsed, err := parseInt(typed); err == nil {
			return parsed
		}
	}
	return 0
}

func boolPtrArg(args map[string]any, name string) *bool {
	value, ok := args[name]
	if !ok {
		return nil
	}
	switch typed := value.(type) {
	case bool:
		return &typed
	case string:
		if typed == "true" {
			v := true
			return &v
		}
		if typed == "false" {
			v := false
			return &v
		}
	}
	return nil
}
