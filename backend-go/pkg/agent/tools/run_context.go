package tools

import (
	"context"
	"fmt"

	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/tasks"
)

// RunContextToolBindings wrap the tasks package's tools about a run: get_current_run,
// get_previous_runs and get_run_detail. Only a task run gets them, since a chat has no
// run to read.
func RunContextToolBindings(runTools *tasks.RunContextTools) []agent.ToolBinding {
	return []agent.ToolBinding{
		{
			Definition: runTools.CurrentDefinition(),
			Run: func(ctx context.Context, agentContext *agent.AgentContext, args map[string]any) (string, error) {
				return runTools.Current(ctx)
			},
		},
		{
			Definition: runTools.PreviousDefinition(),
			Run: func(ctx context.Context, agentContext *agent.AgentContext, args map[string]any) (string, error) {
				limit := 0
				switch typed := args["limit"].(type) {
				case float64:
					limit = int(typed)
				case int:
					limit = typed
				case string:
					if parsed, err := parseInt(typed); err == nil {
						limit = parsed
					}
				}
				return runTools.Previous(ctx, limit, stringArg(args, "status"))
			},
		},
		{
			Definition: runTools.DetailDefinition(),
			Run: func(ctx context.Context, agentContext *agent.AgentContext, args map[string]any) (string, error) {
				id := stringArg(args, "id")
				if id == "" {
					return "", fmt.Errorf("give the run's id, from get_previous_runs")
				}
				return runTools.Detail(ctx, id)
			},
		},
	}
}

func parseInt(text string) (int, error) {
	var value int
	if _, err := fmt.Sscanf(text, "%d", &value); err != nil {
		return 0, err
	}
	return value, nil
}
