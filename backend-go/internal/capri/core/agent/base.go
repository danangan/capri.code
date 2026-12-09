package agent

import (
	"context"
	"encoding/json"
	"fmt"
	"strings"

	"github.com/danangrahma/capri-backend-go/internal/capri/core"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/security"
)

// The agent loop, which chats and tasks share.

const maxAgentSteps = 100

type Agent struct {
	Model         *core.OpenAIChat
	SystemPrompt  string
	Tools         []ToolBinding
	ContextWindow int
	// Task agents keep the first message, the task, verbatim when summarizing.
	KeepFirst bool
	Context   *AgentContext
	Debug     bool
}

func (a *Agent) toolDefinitions() []core.Tool {
	definitions := make([]core.Tool, 0, len(a.Tools))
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
	messages []core.ChatMessage,
	onToken func(string),
	onStep func(string),
	onMessages func([]core.ChatMessage),
) ([]core.ChatMessage, error) {
	for step := 0; step < maxAgentSteps; step++ {
		if err := ctx.Err(); err != nil {
			return messages, err
		}
		messages = a.summarizeIfNeeded(ctx, messages)

		requestMessages := make([]core.ChatMessage, 0, len(messages)+1)
		requestMessages = append(requestMessages, core.ChatMessage{Role: "system", Content: a.SystemPrompt})
		requestMessages = append(requestMessages, messages...)

		answer, usage, err := a.Model.Stream(ctx, requestMessages, a.toolDefinitions(), onToken)
		if err != nil {
			return messages, err
		}
		answer.InputTokens = usage.InputTokens
		answer.OutputTokens = usage.OutputTokens
		messages = append(messages, answer)
		if onMessages != nil {
			onMessages(messages)
		}
		if len(answer.ToolCalls) == 0 {
			return messages, nil
		}
		for _, call := range answer.ToolCalls {
			if onStep != nil {
				onStep(describeCall(call))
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
	return messages, fmt.Errorf("the agent took more than %d steps", maxAgentSteps)
}

func describeCall(call core.ToolCall) string {
	var args map[string]any
	_ = json.Unmarshal([]byte(call.Args), &args)
	var values []string
	for _, value := range args {
		if text, ok := value.(string); ok {
			values = append(values, text)
		}
	}
	description := security.Redact(strings.TrimSpace(call.Name + " " + strings.Join(values, " ")))
	if len(description) > 300 {
		description = description[:300]
	}
	return description
}

func (a *Agent) runTool(ctx context.Context, call core.ToolCall, maxChars int) core.ChatMessage {
	toolMessage := func(content string, failed bool) core.ChatMessage {
		return core.ChatMessage{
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
	// Remove secrets before the model, and the logs, see it
	output = security.Redact(output)
	output = truncateToolOutput(output, maxChars)
	return toolMessage(output, false)
}

// estimateTokens is 2 characters per token, since code and logs tokenize poorly.
func estimateTokens(messages []core.ChatMessage) int {
	characters := 0
	for _, message := range messages {
		characters += len(message.Content) + len(message.Reasoning)
		for _, call := range message.ToolCalls {
			characters += len(call.Args)
		}
	}
	return characters / 2
}

func (a *Agent) summarizeIfNeeded(ctx context.Context, messages []core.ChatMessage) []core.ChatMessage {
	if a.ContextWindow <= 0 || estimateTokens(messages)+len(a.SystemPrompt)/2 < a.ContextWindow/2 {
		return messages
	}
	keepTokens := a.ContextWindow / 4
	kept := 0
	start := len(messages)
	for start > 0 {
		messageTokens := (len(messages[start-1].Content) + len(messages[start-1].Reasoning)) / 2
		if kept+messageTokens > keepTokens {
			break
		}
		kept += messageTokens
		start--
	}
	from := 0
	if a.KeepFirst && len(messages) > 0 {
		from = 1
	}
	if start < from {
		start = from
	}
	if start <= from {
		return messages
	}
	summary := a.summarize(ctx, messages[from:start])
	if summary == "" {
		return messages
	}
	out := make([]core.ChatMessage, 0, len(messages)-start+from+1)
	out = append(out, messages[:from]...)
	out = append(out, core.ChatMessage{Role: "assistant", Name: "summary", Content: "[Summary of the earlier conversation]\n\n" + summary})
	out = append(out, messages[start:]...)
	return out
}

func (a *Agent) summarize(ctx context.Context, messages []core.ChatMessage) string {
	var transcript strings.Builder
	for _, message := range messages {
		fmt.Fprintf(&transcript, "%s: %s\n", message.Role, message.Content)
		for _, call := range message.ToolCalls {
			fmt.Fprintf(&transcript, "tool call %s(%s)\n", call.Name, call.Args)
		}
	}
	if transcript.Len() > 200000 {
		transcript = strings.Builder{}
		transcript.WriteString(messages[len(messages)-1].Content)
	}
	answer, _, err := a.Model.Complete(ctx, []core.ChatMessage{
		{Role: "system", Content: "Summarize the conversation so far for an AI agent that continues it. Keep the user's goal, decisions, changed files, commands and their outcomes, and anything still unfinished. Be concise but complete. Don't add new instructions."},
		{Role: "user", Content: transcript.String()},
	}, nil, "")
	if err != nil {
		return ""
	}
	return strings.TrimSpace(answer.Content)
}
