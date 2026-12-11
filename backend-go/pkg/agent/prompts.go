package agent

import (
	"embed"
	"fmt"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/api_integration"
	"github.com/danangan/capri/backend-go/pkg/skills"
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
	SecretPrompt          = prompt("SECRET_PROMPT")
	RunContextPrompt      = prompt("RUN_CONTEXT_PROMPT")
	TaskDiscoveryPrompt   = prompt("TASK_DISCOVERY_PROMPT")
	TaskToolsPrompt       = prompt("TASK_TOOLS_PROMPT")
	PRSignaturePrompt     = prompt("PR_SIGNATURE_PROMPT")
	TaskRepoPrompt        = prompt("TASK_REPO_PROMPT")
	TaskReposPrompt       = prompt("TASK_REPOS_PROMPT")
	ChatPrompt            = prompt("CHAT_PROMPT")
	ChatRepoPrompt        = prompt("CHAT_REPO_PROMPT")
	ChatNoRepoPrompt      = prompt("CHAT_NO_REPO_PROMPT")
	ChatReposPrompt       = prompt("CHAT_REPOS_PROMPT")
	TitlePrompt           = prompt("TITLE_PROMPT")
)

// FillPrompt substitutes the prompts' {name} placeholders.
func FillPrompt(template string, values map[string]string) string {
	for name, value := range values {
		template = strings.ReplaceAll(template, "{"+name+"}", value)
	}
	return template
}

// SecretsPrompt names the environment variables the sandbox's commands find, and
// nothing else, so the system prompt can say what the agent has without the values
// reaching the model.
func SecretsPrompt(secrets []SecretEnv) string {
	if len(secrets) == 0 {
		return ""
	}
	names := make([]string, 0, len(secrets))
	for _, secret := range secrets {
		names = append(names, secret.Name)
	}
	return FillPrompt(SecretPrompt, map[string]string{"names": strings.Join(names, ", ")})
}

// SecretsPromptFor names the variables only when the sandbox's commands get them, which
// the workspace provider's don't. It also tells the agent to discover secrets with
// list_secrets before claiming one is missing when secrets are saved.
func SecretsPromptFor(provider SandboxProvider, secrets []SecretEnv) string {
	if _, ok := provider.(KeyValueProvider); !ok {
		return ""
	}
	return SecretsPrompt(secrets)
}

// JoinPrompts builds the system prompt: BasePrompt comes first and states its own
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
		parts = append(parts, SkillPrompt)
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
