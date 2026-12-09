package agent

import (
	"context"
	"fmt"
	"strings"
	"time"

	"github.com/danangrahma/capri-backend-go/internal/capri/core"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/api_integration"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/skills"
)

const titleTimeoutSeconds = 30

// Token is part of the reply's text.
type Token struct{ Text string }

// Step is a tool call.
type Step struct{ Description string }

// Done has the messages, with the reply added. They may have been summarized.
type Done struct{ Messages []core.ChatMessage }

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
	ChatID     string
	Repo       string
	BaseBranch *string
	Model      string
	Config     ChatAgentConfig
	Context    *AgentContext
	agent      *Agent
	chatModel  *core.OpenAIChat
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
	systemPrompt := JoinPrompts([]string{prompt}, sandboxProvider.Instructions(), integrations, skillList)

	headers := map[string]string{}
	if strings.Contains(strings.ToLower(config.APIURL), "opencode") {
		headers["x-opencode-session"] = chatID
	}
	chatModel := core.NewOpenAIChat(config.APIURL, config.APIKey, model)
	chatModel.Headers = headers

	context := AgentContextScope(chatID, repo, gitHelper, sandboxProvider, baseBranch)
	return &ChatAgent{
		ChatID: chatID, Repo: repo, BaseBranch: baseBranch, Model: model,
		Config: config, Context: context, chatModel: chatModel,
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
	messages []core.ChatMessage,
	onToken func(string),
	onStep func(string),
	onMessages func([]core.ChatMessage),
) ([]core.ChatMessage, error) {
	return a.agent.Run(ctx, messages, onToken, onStep, onMessages)
}

// WriteTitle returns the model's raw answer, which may need cleaning up.
func (a *ChatAgent) WriteTitle(message, reply string) (string, error) {
	chatModel := core.NewOpenAIChat(a.Config.APIURL, a.Config.APIKey, a.Model)
	chatModel.Timeout = titleTimeoutSeconds * time.Second
	transcript := fmt.Sprintf("<user>\n%s\n</user>\n\n<assistant>\n%s\n</assistant>", message, reply)
	answer, _, err := chatModel.Complete(context.Background(), []core.ChatMessage{
		{Role: "system", Content: TitlePrompt},
		{Role: "user", Content: transcript},
	}, nil, "")
	if err != nil {
		return "", err
	}
	return answer.Content, nil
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
