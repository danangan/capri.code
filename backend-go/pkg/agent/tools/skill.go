package tools

import (
	"context"
	"fmt"

	"github.com/danangrahma/capri-backend-go/pkg/agent"
	"github.com/danangrahma/capri-backend-go/pkg/skills"
)

// SkillToolBindings wrap the skills package's tools: find_skills to search the user's
// saved skills, and load_skill to read one's instructions.
func SkillToolBindings(find *skills.FindSkillsTool, load *skills.LoadSkillTool) []agent.ToolBinding {
	return []agent.ToolBinding{
		{
			Definition: find.Definition(),
			Run: func(ctx context.Context, agentContext *agent.AgentContext, args map[string]any) (string, error) {
				return find.Run(stringArg(args, "query")), nil
			},
		},
		{
			Definition: load.Definition(),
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
				return load.Run(fmt.Sprint(args["name"]), part), nil
			},
		},
	}
}
