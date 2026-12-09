package tools

import (
	"context"
	"fmt"
	"strings"

	"github.com/danangrahma/capri-backend-go/internal/capri/core"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/agent"
)

// WriteTodos is LangChain's TodoListMiddleware tool: it keeps the plan the agent is
// following, so longer tasks show their steps.
func WriteTodos() agent.ToolBinding {
	return agent.ToolBinding{
		Definition: core.Tool{
			Type: "function",
			Function: core.ToolFunction{
				Name:        "write_todos",
				Description: "Create or update the todo list for the work in progress. Each todo has content and a status of pending, in_progress or completed. Use it for work with several steps.",
				Parameters: map[string]any{
					"type": "object",
					"properties": map[string]any{
						"todos": map[string]any{
							"type": "array",
							"items": map[string]any{
								"type": "object",
								"properties": map[string]any{
									"content": map[string]any{"type": "string"},
									"status": map[string]any{
										"type": "string",
										"enum": []string{"pending", "in_progress", "completed"},
									},
								},
								"required": []string{"content", "status"},
							},
						},
					},
					"required": []string{"todos"},
				},
			},
		},
		Run: func(ctx context.Context, agentContext *agent.AgentContext, args map[string]any) (string, error) {
			var todos []map[string]any
			if values, ok := args["todos"].([]any); ok {
				for _, value := range values {
					if todo, ok := value.(map[string]any); ok {
						todos = append(todos, todo)
					}
				}
			}
			agentContext.Todos = todos
			lines := make([]string, 0, len(todos))
			for _, todo := range todos {
				lines = append(lines, fmt.Sprintf("[%v] %v", todo["status"], todo["content"]))
			}
			return "Updated todo list to:\n" + strings.Join(lines, "\n"), nil
		},
	}
}
