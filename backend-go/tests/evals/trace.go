package evals

import (
	"encoding/json"
	"fmt"
	"strings"

	"github.com/danangrahma/capri-backend-go/internal/capri/core"
)

const (
	MaxStepChars = 2000
	minStepChars = 250
)

// Step is what the agent decided (its message and tool calls) or what a tool returned.
type Step struct {
	Type      string `json:"type"`
	Name      string `json:"name,omitempty"`
	Content   string `json:"content,omitempty"`
	ToolCalls string `json:"tool_calls,omitempty"`
	Failed    bool   `json:"failed,omitempty"`
}

func Truncate(text string, maxChars int) string {
	runes := []rune(text)
	if len(runes) <= maxChars {
		return text
	}
	return fmt.Sprintf("%s… [%d chars truncated]", string(runes[:maxChars]), len(runes)-maxChars)
}

// Steps lists the agent's messages after the first user message, each part cut to
// maxChars. The system prompt and task are left out: the judges get the task as input.
func Steps(messages []core.ChatMessage, maxChars int) []Step {
	steps := []Step{}
	for _, message := range messages {
		switch message.Role {
		case "assistant":
			step := Step{Type: "llm", Content: Truncate(message.Content, maxChars)}
			if len(message.ToolCalls) > 0 {
				calls := make([]map[string]any, 0, len(message.ToolCalls))
				for _, call := range message.ToolCalls {
					var args any = call.Args
					if json.Valid([]byte(call.Args)) {
						args = json.RawMessage(call.Args)
					}
					calls = append(calls, map[string]any{"name": call.Name, "args": args})
				}
				encoded, _ := json.Marshal(calls)
				step.ToolCalls = Truncate(string(encoded), maxChars)
			}
			steps = append(steps, step)
		case "tool":
			steps = append(steps, Step{
				Type: "tool", Name: message.Name, Failed: message.Failed,
				Content: Truncate(message.Content, maxChars),
			})
		}
	}
	return steps
}

func render(steps []Step) string {
	encoded, _ := json.MarshalIndent(steps, "", "  ")
	return string(encoded)
}

// RenderSteps fits the steps in maxChars: it shortens every step first, then leaves out
// steps from the middle of the run.
func RenderSteps(messages []core.ChatMessage, maxChars int) string {
	stepChars := MaxStepChars
	steps := Steps(messages, stepChars)
	for len(render(steps)) > maxChars && stepChars > minStepChars {
		stepChars /= 2
		steps = Steps(messages, stepChars)
	}
	all := steps
	for keep := len(all) - 1; len(render(steps)) > maxChars && keep >= 2; keep-- {
		tail := keep / 2
		omitted := Step{Type: "omitted", Content: fmt.Sprintf("[%d steps omitted]", len(all)-keep)}
		steps = append(append(append([]Step{}, all[:keep-tail]...), omitted), all[len(all)-tail:]...)
	}
	return render(steps)
}

// LastReply is the agent's final message: the last assistant message with text.
func LastReply(messages []core.ChatMessage) string {
	for i := len(messages) - 1; i >= 0; i-- {
		if messages[i].Role == "assistant" && strings.TrimSpace(messages[i].Content) != "" {
			return messages[i].Content
		}
	}
	return ""
}
