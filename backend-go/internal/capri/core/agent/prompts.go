package agent

import (
	"embed"
	"fmt"
	"strings"

	"github.com/danangrahma/capri-backend-go/internal/capri/core/api_integration"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/skills"
)

//go:embed prompts/*.txt
var promptFiles embed.FS

func prompt(name string) string {
	data, err := promptFiles.ReadFile("prompts/" + name + ".txt")
	if err != nil {
		panic(fmt.Sprintf("missing prompt %s: %v", name, err))
	}
	return string(data)
}

var (
	BasePrompt            = prompt("BASE_PROMPT")
	TaskPrompt            = prompt("TASK_PROMPT")
	UserInstructionsStart = prompt("USER_INSTRUCTIONS_START")
	UserInstructionsEnd   = prompt("USER_INSTRUCTIONS_END")
	DeliveryRule          = prompt("DELIVERY_RULE")
	TaskRulesPrompt       = prompt("TASK_RULES_PROMPT")
	ResumePrompt          = prompt("RESUME_PROMPT")
	ResultsPrompt         = prompt("RESULTS_PROMPT")
	IntegrationPrompt     = prompt("INTEGRATION_PROMPT")
	SkillPrompt           = prompt("SKILL_PROMPT")
	TaskRepoPrompt        = prompt("TASK_REPO_PROMPT")
	TaskReposPrompt       = prompt("TASK_REPOS_PROMPT")
	ChatPrompt            = prompt("CHAT_PROMPT")
	ChatRepoPrompt        = prompt("CHAT_REPO_PROMPT")
	ChatNoRepoPrompt      = prompt("CHAT_NO_REPO_PROMPT")
	ChatReposPrompt       = prompt("CHAT_REPOS_PROMPT")
	TitlePrompt           = prompt("TITLE_PROMPT")
)

// FillPrompt substitutes the {name} placeholders Python's str.format handles.
func FillPrompt(template string, values map[string]string) string {
	for name, value := range values {
		template = strings.ReplaceAll(template, "{"+name+"}", value)
	}
	return template
}

// JoinPrompts mirrors base._join_prompts: BasePrompt comes first and states its own
// precedence, so later parts, such as the user's own instructions, can't remove it.
func JoinPrompts(
	mode []string,
	sandbox string,
	integrations []api_integration.ApiIntegration,
	skillList []skills.Skill,
	end ...string,
) string {
	parts := []string{BasePrompt}
	parts = append(parts, mode...)
	parts = append(parts, sandbox)
	if len(integrations) > 0 {
		parts = append(parts, IntegrationPrompt)
	}
	if len(skillList) > 0 {
		lines := make([]string, 0, len(skillList))
		for _, skill := range skillList {
			lines = append(lines, "- "+skill.Name+": "+skill.Description)
		}
		parts = append(parts, strings.ReplaceAll(SkillPrompt, "{skills}", strings.Join(lines, "\n")))
	}
	parts = append(parts, end...)
	trimmed := make([]string, 0, len(parts))
	for _, part := range parts {
		if text := strings.TrimSpace(part); text != "" {
			trimmed = append(trimmed, text)
		}
	}
	return strings.Join(trimmed, "\n\n")
}
