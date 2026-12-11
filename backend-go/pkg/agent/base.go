package agent

import (
	"context"
	"encoding/json"
	"fmt"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/security"
)

// The agent loop, which chats and tasks share.

type Agent struct {
	Model         *llm.OpenAIChat
	SystemPrompt  string
	Tools         []ToolBinding
	ContextWindow int
	// Task agents keep the first message, the task, verbatim when summarizing.
	KeepFirst bool
	Context   *AgentContext
	Debug     bool
	// Since the agent was made. One call at a time, so it needs no lock.
	Tokens TokenUsage
	// Confirm asks the user before a tool that needs confirmation runs. It returns true
	// to run it, or false to skip it. When nil, such tools run.
	Confirm func(ctx context.Context, call llm.ToolCall, args map[string]any) (bool, error)
}

func (a *Agent) toolDefinitions() []llm.Tool {
	definitions := make([]llm.Tool, 0, len(a.Tools))
	for _, tool := range a.Tools {
		definitions = append(definitions, tool.Definition)
	}
	return definitions
}

// Run streams the model's text through onToken and each tool call through onStep, then
// returns the conversation with the reply added. onMessages is called after each
// message the model or a tool adds.
func (a *Agent) Run(
	ctx context.Context,
	messages []llm.ChatMessage,
	onToken func(string),
	onStep func(string),
	onMessages func([]llm.ChatMessage),
) ([]llm.ChatMessage, error) {
	// No step limit: a task stops at its timeout, a chat when the user stops it.
	for {
		if err := ctx.Err(); err != nil {
			return messages, err
		}
		messages = a.summarizeIfNeeded(ctx, messages)

		requestMessages := make([]llm.ChatMessage, 0, len(messages)+1)
		requestMessages = append(requestMessages, llm.ChatMessage{Role: "system", Content: a.SystemPrompt})
		requestMessages = append(requestMessages, messages...)

		answer, usage, err := a.Model.Stream(ctx, requestMessages, a.toolDefinitions(), onToken)
		if err != nil {
			return messages, err
		}
		answer.InputTokens = usage.InputTokens
		answer.OutputTokens = usage.OutputTokens
		a.Tokens.add(usage)
		if usage.InputTokens > 0 {
			a.Tokens.ContextTokens = usage.InputTokens + usage.OutputTokens
		}
		messages = append(messages, answer)
		if onMessages != nil {
			onMessages(messages)
		}
		if len(answer.ToolCalls) == 0 {
			return messages, nil
		}
		for _, call := range answer.ToolCalls {
			if onStep != nil {
				onStep(describeCall(call, a.secretValues()))
			}
		}

		maxPerCall := a.ContextWindow / 2 / max(len(answer.ToolCalls), 1)
		for _, call := range answer.ToolCalls {
			messages = append(messages, a.runTool(ctx, call, maxPerCall))
			if onMessages != nil {
				onMessages(messages)
			}
		}
	}
}

// secretValues is what the sandbox's commands find in their environment. A chat agent
// keeps its context across replies, so they're read each time.
func (a *Agent) secretValues() []string {
	values := []string{}
	if a.Context == nil {
		return values
	}
	for _, secret := range a.Context.Secrets {
		if secret.Value != "" {
			values = append(values, secret.Value)
		}
	}
	return values
}

func describeCall(call llm.ToolCall, secrets []string) string {
	var args map[string]any
	_ = json.Unmarshal([]byte(call.Args), &args)
	var values []string
	for _, value := range args {
		if text, ok := value.(string); ok {
			values = append(values, text)
		}
	}
	description := security.RedactValues(strings.TrimSpace(call.Name+" "+strings.Join(values, " ")), secrets)
	description = security.Redact(description)
	if len(description) > 300 {
		description = description[:300]
	}
	return description
}

func (a *Agent) runTool(ctx context.Context, call llm.ToolCall, maxChars int) llm.ChatMessage {
	toolMessage := func(content string, failed bool) llm.ChatMessage {
		return llm.ChatMessage{
			Role: "tool", Content: content, Name: call.Name,
			ToolCallID: call.ID, Failed: failed,
		}
	}

	// Otherwise, the agent could replace a real secret with the placeholder
	if strings.Contains(call.Args, "[REDACTED_SECRET]") {
		return toolMessage(
			"Not run: [REDACTED_SECRET] stands for a hidden value, so it can't be used in a tool call. Keep the real value by only editing the text around it, or ask the user for help.",
			true,
		)
	}
	var binding *ToolBinding
	for i := range a.Tools {
		if a.Tools[i].Definition.Function.Name == call.Name {
			binding = &a.Tools[i]
			break
		}
	}
	if binding == nil {
		return toolMessage("Error: there's no tool called "+call.Name, true)
	}
	var args map[string]any
	if err := json.Unmarshal([]byte(call.Args), &args); err != nil {
		return toolMessage("Error: the arguments aren't valid JSON: "+err.Error(), true)
	}

	if binding.NeedsConfirmation && a.Confirm != nil {
		ok, err := a.Confirm(ctx, call, args)
		if err != nil {
			return toolMessage("Error: "+err.Error(), true)
		}
		if !ok {
			return toolMessage("The user cancelled this action. Don't try it again unless the user asks.", false)
		}
	}

	output, err := func() (result string, err error) {
		defer func() {
			if recovered := recover(); recovered != nil {
				err = fmt.Errorf("panic: %v", recovered)
			}
		}()
		return binding.Run(ctx, a.Context, args)
	}()

	if err != nil {
		if binding.Integration {
			return toolMessage("Error: "+err.Error(), true)
		}
		return toolMessage("Error: "+err.Error(), true)
	}
	// Remove secrets before the model, and the logs, see it. The saved ones too, since
	// a command may print one in a format Redact doesn't know
	output = security.RedactValues(output, a.secretValues())
	output = security.Redact(output)
	output = truncateToolOutput(output, maxChars)
	return toolMessage(output, false)
}

// estimateTokens is 2 characters per token, since code and logs tokenize poorly.
func estimateTokens(messages []llm.ChatMessage) int {
	characters := 0
	for _, message := range messages {
		characters += len(message.Content) + len(message.Reasoning)
		for _, call := range message.ToolCalls {
			characters += len(call.Args)
		}
	}
	return characters / 2
}
