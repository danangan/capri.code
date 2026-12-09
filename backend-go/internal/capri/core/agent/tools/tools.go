// Package tools mirrors core/agent/tools.
package tools

import (
	"github.com/danangrahma/capri-backend-go/internal/capri/core"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/agent"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/api_integration"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/skills"
)

// CreateTools returns every tool the agent has. The API integrations' and skills' only
// if there are some.
func CreateTools(
	model *core.OpenAIChat,
	contextWindow int,
	integrations []api_integration.ApiIntegration,
	skillList []skills.Skill,
) []agent.ToolBinding {
	tools := []agent.ToolBinding{
		WriteTodos(),
		RunGithubCommand(),
		CallGithubAPI(),
		RunCommand(),
		Calculator(),
		WebBrowser(model, contextWindow/2),
	}
	tools = append(tools, CreateAPITools(integrations)...)
	if len(skillList) > 0 {
		skillTool := &skills.SkillTool{Skills: skillList, MaxChars: contextWindow / 4}
		tools = append(tools, SkillToolBinding(skillTool))
	}
	return tools
}
