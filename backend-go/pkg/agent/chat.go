package agent

import (
	"context"
	"fmt"
	"strings"
	"time"

	"github.com/danangan/capri/backend-go/pkg/api_integration"
	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/skills"
)

const titleTimeoutSeconds = 30

// Token is part of the reply's text.
type Token struct{ Text string }

// Step is a tool call.
type Step struct{ Description string }

// Done has the messages, with the reply added. They may have been summarized.
type Done struct{ Messages []llm.ChatMessage }

type ChatAgentConfig struct {
	ContextWindow int
	APIURL        string
	APIKey        string
	Debug         bool
}

// ChatAgent is the agent for a chat, with the chat's settings. Its sandbox lasts until
// Close, across replies. Its system prompt is fixed: the user can't change it, unlike a
// task's instructions.
type ChatAgent struct {
	ChatID       string
	Repo         string
	BaseBranch   *string
	Model        string
	Config       ChatAgentConfig
	Context      *AgentContext
	SystemPrompt string
	agent        *Agent
	chatModel    *llm.OpenAIChat
}

func NewChatAgent(
	chatID string,
	repos []string,
	baseBranch *string,
	model string,
	config ChatAgentConfig,
	gitHelper GitHelper,
	sandboxProvider SandboxProvider,
	agentTools []ToolBinding,
	integrations []api_integration.ApiIntegration,
	skillList []skills.Skill,
	gitBaseURL, apiBaseURL string,
	secrets []SecretEnv,
	secretMetas []SecretMeta,
	signatureIDs bool,
) *ChatAgent {
	repo := ""
	if len(repos) > 0 {
		repo = repos[0]
	}
	if gitBaseURL == "" {
		gitBaseURL = "https://github.com"
	}
	if apiBaseURL == "" {
		apiBaseURL = "https://api.github.com"
	}
	baseURLs := map[string]string{"git_base_url": gitBaseURL, "api_base_url": apiBaseURL}

	prompt := ChatPrompt
	if len(repos) > 1 {
		prompt += FillPrompt(ChatReposPrompt, map[string]string{
			"repos": strings.Join(repos, ", "), "base_branch": baseBranchText(baseBranch),
			"git_base_url": baseURLs["git_base_url"], "api_base_url": baseURLs["api_base_url"],
		})
	} else if len(repos) == 1 {
		prompt += FillPrompt(ChatRepoPrompt, map[string]string{
			"repo": repo, "base_branch": baseBranchText(baseBranch),
			"git_base_url": baseURLs["git_base_url"], "api_base_url": baseURLs["api_base_url"],
		})
	} else {
		prompt += FillPrompt(ChatNoRepoPrompt, map[string]string{
			"git_base_url": baseURLs["git_base_url"], "api_base_url": baseURLs["api_base_url"],
		})
	}
	end := []string{}
	// Only the agent with the tools is told about them
	if HasTaskTools(agentTools) {
		end = append(end, TaskToolsPrompt)
	}
	if HasTaskDiscoveryTools(agentTools) {
		end = append(end, TaskDiscoveryPrompt)
	}
	end = append(end, SecretsPromptFor(sandboxProvider, secrets), ChatSignature(chatID, signatureIDs))
	systemPrompt := JoinPrompts([]string{prompt}, sandboxProvider.Instructions(), integrations, skillList, end...)

	headers := map[string]string{}
	if strings.Contains(strings.ToLower(config.APIURL), "opencode") {
		headers["x-opencode-session"] = chatID
	}
	chatModel := llm.NewOpenAIChat(config.APIURL, config.APIKey, model)
	chatModel.Headers = headers

	context := AgentContextScope(chatID, repo, gitHelper, sandboxProvider, baseBranch)
	context.Secrets = secrets
	context.SecretMetas = secretMetas
	return &ChatAgent{
		ChatID: chatID, Repo: repo, BaseBranch: baseBranch, Model: model,
		Config: config, Context: context, SystemPrompt: systemPrompt, chatModel: chatModel,
		agent: &Agent{
			Model: chatModel, SystemPrompt: systemPrompt, Tools: agentTools,
			ContextWindow: config.ContextWindow, Context: context, Debug: config.Debug,
		},
	}
}

// Reply streams the reply's text as the model writes it, and its tool calls, then
// returns the messages.
func (a *ChatAgent) Reply(
	ctx context.Context,
	messages []llm.ChatMessage,
	onToken func(string),
	onStep func(string),
	onMessages func([]llm.ChatMessage),
) ([]llm.ChatMessage, error) {
	return a.agent.Run(ctx, messages, onToken, onStep, onMessages)
}

// SetConfirm sets the confirmation callback for tools that need it. Pass nil to clear.
func (a *ChatAgent) SetConfirm(confirm func(ctx context.Context, call llm.ToolCall, args map[string]any) (bool, error)) {
	a.agent.Confirm = confirm
}

// Tokens is what the agent used since it was made.
func (a *ChatAgent) Tokens() TokenUsage {
	return a.agent.Tokens
}

// WriteTitle returns the model's raw answer, which may need cleaning up, and its usage.
func (a *ChatAgent) WriteTitle(message, reply string) (string, llm.Usage, error) {
	chatModel := llm.NewOpenAIChat(a.Config.APIURL, a.Config.APIKey, a.Model)
	chatModel.Timeout = titleTimeoutSeconds * time.Second
	transcript := fmt.Sprintf("<user>\n%s\n</user>\n\n<assistant>\n%s\n</assistant>", message, reply)
	answer, usage, err := chatModel.Complete(context.Background(), []llm.ChatMessage{
		{Role: "system", Content: TitlePrompt},
		{Role: "user", Content: transcript},
	}, nil, "")
	if err != nil {
		return "", usage, err
	}
	return answer.Content, usage, nil
}

// Close stops the sandbox, if the agent created one. The agent can't be used after.
func (a *ChatAgent) Close() {
	a.Context.Close()
}

func baseBranchText(branch *string) string {
	if branch == nil {
		return ""
	}
	return *branch
}
