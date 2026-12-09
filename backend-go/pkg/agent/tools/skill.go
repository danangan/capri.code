package tools

import (
	"context"
	"fmt"

	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/skills"
)

// SkillToolBindings wrap the skills package's tools: list_all_skills, find_skills and
// load_skills.
func SkillToolBindings(skillTools *skills.SkillTools) []agent.ToolBinding {
	return []agent.ToolBinding{
		{
			Definition: skillTools.ListDefinition(),
			Run: func(ctx context.Context, agentContext *agent.AgentContext, args map[string]any) (string, error) {
				return skillTools.ListAll(), nil
			},
		},
		{
			Definition: skillTools.FindDefinition(),
			Run: func(ctx context.Context, agentContext *agent.AgentContext, args map[string]any) (string, error) {
				return skillTools.Find(stringArg(args, "search")), nil
			},
		},
		{
			Definition: skillTools.LoadDefinition(),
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
				return skillTools.Load(fmt.Sprint(args["skill_name"]), stringArg(args, "file"), part), nil
			},
		},
	}
}
