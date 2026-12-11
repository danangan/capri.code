// Package tools has the agent's tools.
package tools

import (
	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/api_integration"
	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/skills"
	"github.com/danangan/capri/backend-go/pkg/tasks"
)

// CreateTools returns every tool the agent has. The API integrations', skills' and
// secrets' only if there are some. The skill tools search the saved skills, so the
// system prompt only has to say that they exist.
func CreateTools(
	model *llm.OpenAIChat,
	contextWindow int,
	integrations []api_integration.ApiIntegration,
	skillList []skills.Skill,
	secretMetas []agent.SecretMeta,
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
		tools = append(tools, SkillToolBindings(&skills.SkillTools{Skills: skillList, MaxChars: contextWindow / 4})...)
	}
	tools = append(tools, CreateSecretTools(secretMetas)...)
	return tools
}

// CreateChatTools is CreateTools with the tools about tasks too, which only a chat gets:
// the agent sets tasks up from what the user describes in chat, and reads them back.
func CreateChatTools(
	model *llm.OpenAIChat,
	contextWindow int,
	integrations []api_integration.ApiIntegration,
	skillList []skills.Skill,
	secretMetas []agent.SecretMeta,
	taskTools *tasks.TaskTools,
	discovery *tasks.TaskDiscoveryTools,
) []agent.ToolBinding {
	created := CreateTools(model, contextWindow, integrations, skillList, secretMetas)
	if taskTools != nil {
		created = append(created, TaskToolBindings(taskTools)...)
	}
	if discovery != nil {
		created = append(created, TaskDiscoveryToolBindings(discovery)...)
	}
	return created
}

// CreateTaskTools is CreateTools with the tools about the run and other tasks too,
// which only a task run gets: a chat has no run to read.
func CreateTaskTools(
	model *llm.OpenAIChat,
	contextWindow int,
	integrations []api_integration.ApiIntegration,
	skillList []skills.Skill,
	secretMetas []agent.SecretMeta,
	runTools *tasks.RunContextTools,
	discovery *tasks.TaskDiscoveryTools,
) []agent.ToolBinding {
	created := CreateTools(model, contextWindow, integrations, skillList, secretMetas)
	if runTools != nil {
		created = append(created, RunContextToolBindings(runTools)...)
	}
	if discovery != nil {
		created = append(created, TaskDiscoveryToolBindings(discovery)...)
	}
	return created
}
