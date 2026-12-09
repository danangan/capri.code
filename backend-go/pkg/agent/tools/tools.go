// Package tools has the agent's tools.
package tools

import (
	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/api_integration"
	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/skills"
)

// CreateTools returns every tool the agent has. The API integrations' and skills' only
// if there are some. The skill tools search the saved skills, so the system prompt only
// has to say that they exist.
func CreateTools(
	model *llm.OpenAIChat,
	contextWindow int,
	integrations []api_integration.ApiIntegration,
	skillList []skills.Skill,
) []agent.ToolBinding {
	tools := []agent.ToolBinding{
		WriteTodos(),
		RunGithubCommand(),
		CallGithubAPI(),
		RunGhCommand(),
		RunCommand(),
		Calculator(),
		WebBrowser(model, contextWindow/2),
	}
	tools = append(tools, CreateAPITools(integrations)...)
	if len(skillList) > 0 {
		find := &skills.FindSkillsTool{Skills: skillList}
		load := &skills.LoadSkillTool{Skills: skillList, MaxChars: contextWindow / 4}
		tools = append(tools, SkillToolBindings(find, load)...)
	}
	return tools
}
