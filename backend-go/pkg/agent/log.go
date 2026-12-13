package agent

import (
	"fmt"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/llm"
)

// ToLog is a message as the run's log shows it.
func ToLog(message llm.ChatMessage) map[string]any {
	if message.Name == "summary" {
		return map[string]any{"type": "summary", "content": message.Content}
	}
	log := map[string]any{"type": messageType(message), "content": message.Content}
	switch message.Role {
	case "assistant":
		log["reasoning"] = message.Reasoning
		calls := make([]map[string]any, 0, len(message.ToolCalls))
		for _, call := range message.ToolCalls {
			calls = append(calls, map[string]any{"id": call.ID, "name": call.Name, "args": call.Args})
		}
		log["tool_calls"] = calls
		if message.InputTokens > 0 {
			log["input_tokens"] = message.InputTokens
		}
		if message.OutputTokens > 0 {
			log["output_tokens"] = message.OutputTokens
		}
	case "tool":
		log["name"] = message.Name
		log["tool_call_id"] = message.ToolCallID
		log["failed"] = message.Failed
	}
	return log
}

func messageType(message llm.ChatMessage) string {
	switch message.Role {
	case "assistant":
		return "ai"
	case "user":
		return "human"
	case "tool":
		return "tool"
	case "system":
		return "system"
	default:
		return message.Role
	}
}

// MessageLogger logs each message once. Summarizing removes messages from the agent's
// history, but the ones it keeps have the same content.
type MessageLogger struct {
	seen map[string]int
}

func NewMessageLogger() *MessageLogger {
	return &MessageLogger{seen: map[string]int{}}
}

func fingerprint(message llm.ChatMessage) string {
	var calls []string
	for _, call := range message.ToolCalls {
		calls = append(calls, call.ID+":"+call.Name)
	}
	return fmt.Sprintf("%s|%s|%s|%s|%t", message.Role, message.Name, message.ToolCallID, strings.Join(calls, ","), message.Failed) + "|" + message.Content
}

// Mark records messages as already logged, without returning logs for them. A
// resumed run uses it for the history it was saved with, which was logged before
// the interruption.
func (l *MessageLogger) Mark(messages []llm.ChatMessage) {
	for _, message := range messages {
		key := fingerprint(message)
		l.seen[key]++
	}
}

func (l *MessageLogger) NewLogs(messages []llm.ChatMessage) []map[string]any {
	logs := []map[string]any{}
	for _, message := range messages {
		key := fingerprint(message)
		count := l.seen[key]
		l.seen[key] = count + 1
		if count > 0 {
			continue
		}
		logs = append(logs, ToLog(message))
	}
	return logs
}
