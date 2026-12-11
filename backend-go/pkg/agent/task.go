package agent

import (
	"context"
	"fmt"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/api_integration"
	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/settings"
	"github.com/danangan/capri/backend-go/pkg/skills"
)

// TaskAgent does a task in the background, with no one to ask. Its instructions can be
// the user's own. One for each run.
type TaskAgent struct {
	TaskID       string
	RunID        string
	Repo         string
	Repos        []string
	Instruction  string
	Messages     []llm.ChatMessage
	Logged       []llm.ChatMessage
	SystemPrompt string
	Context      *AgentContext
	agent        *Agent
}

func NewTaskAgent(
	taskID, runID, model string,
	repos []string,
	instruction string,
	llmConfig settings.LLMConfig,
	contextWindow int,
	gitHelper GitHelper,
	sandboxProvider SandboxProvider,
	systemPrompt *string,
	debugMode bool,
	gitBaseURL, apiBaseURL string,
	integrations []api_integration.ApiIntegration,
	skillList []skills.Skill,
	history []llm.ChatMessage,
	agentTools []ToolBinding,
	secrets []SecretEnv,
	secretMetas []SecretMeta,
	signatureIDs bool,
) *TaskAgent {
	repo := ""
	if len(repos) > 0 {
		repo = repos[0]
	}
	text := "Task:\n" + instruction
	if len(repos) > 0 {
		label := "Repository"
		if len(repos) > 1 {
			label = "Repositories"
		}
		text = fmt.Sprintf("%s: %s\n\n%s", label, strings.Join(repos, ", "), text)
	}
	messages := []llm.ChatMessage{{Role: "user", Content: text}}
	var logged []llm.ChatMessage
	if history != nil {
		logged = history
		messages = resumeMessages(logged)
	}
	if gitBaseURL == "" {
		gitBaseURL = "https://github.com"
	}
	if apiBaseURL == "" {
		apiBaseURL = "https://api.github.com"
	}
	baseURLs := map[string]string{"git_base_url": gitBaseURL, "api_base_url": apiBaseURL}

	parts := createTaskPrompt(systemPrompt, repos, baseURLs)
	end := []string{}
	// Only the agent with the run tools is told about them
	if HasRunContextTools(agentTools) {
		end = append(end, RunContextPrompt)
	}
	if HasTaskDiscoveryTools(agentTools) {
		end = append(end, TaskDiscoveryPrompt)
	}
	end = append(end, ResultsPrompt, SecretsPromptFor(sandboxProvider, secrets),
		TaskRunSignature(taskID, runID, signatureIDs))
	fullPrompt := JoinPrompts(parts, sandboxProvider.Instructions(), integrations, skillList, end...)

	headers := map[string]string{}
	if strings.Contains(strings.ToLower(llmConfig.APIURL), "opencode") {
		headers["x-opencode-session"] = runID
	}
	chatModel := llm.NewOpenAIChat(llmConfig.APIURL, llmConfig.APIKey, model)
	chatModel.Headers = headers

	// The run's id, not the task's, since each run needs its own folder and VM
	context := AgentContextScope(runID, repo, gitHelper, sandboxProvider, nil)
	// A finished task's VM is stopped, not deleted, so the run can be retried with its
	// files still there. The cleanup worker deletes it after long enough.
	context.RetainSandbox = true
	context.Secrets = secrets
	context.SecretMetas = secretMetas
	return &TaskAgent{
		TaskID: taskID, RunID: runID, Repo: repo, Repos: repos, Instruction: instruction,
		Messages: messages, Logged: logged, SystemPrompt: fullPrompt, Context: context,
		agent: &Agent{
			Model: chatModel, SystemPrompt: fullPrompt, Tools: agentTools,
			ContextWindow: contextWindow, Context: context, Debug: debugMode, KeepFirst: true,
		},
	}
}

func createTaskPrompt(custom *string, repos []string, baseURLs map[string]string) []string {
	instructions := TaskPrompt
	if custom != nil {
		// Not formatted, since it can have braces
		instructions = UserInstructionsStart + strings.TrimSpace(*custom) + UserInstructionsEnd
	}
	parts := []string{instructions, TaskRulesPrompt}
	if len(repos) > 1 {
		parts = append(parts, FillPrompt(TaskReposPrompt, map[string]string{
			"repos":        strings.Join(repos, ", "),
			"git_base_url": baseURLs["git_base_url"], "api_base_url": baseURLs["api_base_url"],
		}))
	} else if len(repos) == 1 {
		parts = append(parts, FillPrompt(TaskRepoPrompt, map[string]string{
			"repo":         repos[0],
			"git_base_url": baseURLs["git_base_url"], "api_base_url": baseURLs["api_base_url"],
		}))
	}
	return parts
}

// Tokens is what the agent used since it was made, not since the run started.
func (a *TaskAgent) Tokens() TokenUsage {
	return a.agent.Tokens
}

// Start yields the whole system prompt, then each message as it's added. Stops at the
// next step if isStopping becomes true. Passes the messages to saveHistory after each
// step, to continue from if it's interrupted. A continued run only logs new messages.
func (a *TaskAgent) Start(
	ctx context.Context,
	isStopping func() bool,
	saveHistory func([]llm.ChatMessage),
	onLog func(map[string]any),
) (string, error) {
	logger := NewMessageLogger()
	if len(a.Logged) > 0 {
		for _, log := range logger.NewLogs(a.Logged) {
			onLog(log)
		}
	} else {
		onLog(map[string]any{"type": "system", "content": a.SystemPrompt})
	}
	defer a.Context.Close()

	runContext, cancel := context.WithCancel(ctx)
	defer cancel()
	result := ""
	saveHistory(a.Messages)

	stopped := false
	collect := func(messages []llm.ChatMessage) {
		for _, log := range logger.NewLogs(messages) {
			if content, ok := log["content"].(string); ok {
				result = content
			}
			onLog(log)
		}
		saveHistory(messages)
		if isStopping() {
			stopped = true
			cancel()
		}
	}

	messages, err := a.agent.Run(runContext, a.Messages, nil, nil, collect)
	a.Messages = messages
	if err != nil && !stopped {
		return result, err
	}
	return result, nil
}

// resumeMessages answers the tool calls that were interrupted, since the model needs a
// result for each, and tells it the run continues.
func resumeMessages(messages []llm.ChatMessage) []llm.ChatMessage {
	answered := map[string]bool{}
	for _, message := range messages {
		if message.Role == "tool" && message.ToolCallID != "" {
			answered[message.ToolCallID] = true
		}
	}
	resumed := make([]llm.ChatMessage, 0, len(messages)+2)
	for _, message := range messages {
		resumed = append(resumed, message)
		if message.Role == "assistant" {
			for _, call := range message.ToolCalls {
				if answered[call.ID] {
					continue
				}
				resumed = append(resumed, llm.ChatMessage{
					Role: "tool", Name: call.Name, ToolCallID: call.ID, Failed: true,
					Content: "Interrupted: the worker stopped while this was running, so it may or may not have taken effect.",
				})
			}
		}
	}
	resumed = append(resumed, llm.ChatMessage{Role: "user", Content: ResumePrompt})
	return resumed
}

// HasRunContextTools is whether the agent can read its own run, which only a task run
// can. The system prompt only mentions the tools when they're there.
func HasRunContextTools(agentTools []ToolBinding) bool {
	for _, binding := range agentTools {
		if binding.Definition.Function.Name == "get_current_run" {
			return true
		}
	}
	return false
}

// HasTaskTools is whether the agent can create and edit tasks.
func HasTaskTools(agentTools []ToolBinding) bool {
	for _, binding := range agentTools {
		if binding.Definition.Function.Name == "create_task" {
			return true
		}
	}
	return false
}

// HasTaskDiscoveryTools is whether the agent can discover other tasks.
func HasTaskDiscoveryTools(agentTools []ToolBinding) bool {
	for _, binding := range agentTools {
		if binding.Definition.Function.Name == "list_tasks" {
			return true
		}
	}
	return false
}
