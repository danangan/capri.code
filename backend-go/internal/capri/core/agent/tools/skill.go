package tools

import (
	"context"
	"fmt"

	"github.com/danangrahma/capri-backend-go/internal/capri/core/agent"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/skills"
)

// SkillToolBinding wraps skills.tool.create_skill_tool's tool.
func SkillToolBinding(tool *skills.SkillTool) agent.ToolBinding {
	return agent.ToolBinding{
		Definition: tool.Definition(),
		Run: func(ctx context.Context, agentContext *agent.AgentContext, args map[string]any) (string, error) {
			part := 1
			if value, ok := args["part"]; ok {
				switch typed := value.(type) {
				case float64:
					part = int(typed)
				case int:
					part = typed
				}
			}
			return tool.Run(fmt.Sprint(args["name"]), part), nil
		},
	}
}
