package agent_test

import (
	"context"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/agent/tools"
	"github.com/danangan/capri/backend-go/pkg/llm"
)

func TestAgentRunsToolCallsThroughLangChain(t *testing.T) {
	var requests int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/event-stream")
		if atomic.AddInt32(&requests, 1) == 1 {
			fmt.Fprint(w, "data: {\"choices\":[{\"delta\":{\"content\":\"Let me calculate. \"}}]}\n\n")
			fmt.Fprint(w, "data: {\"choices\":[{\"delta\":{\"tool_calls\":[{\"index\":0,\"id\":\"call_1\",\"type\":\"function\",\"function\":{\"name\":\"calculator\",\"arguments\":\"{\\\"expression\\\":\\\"1+1\\\"}\"}}]}}]}\n\n")
			fmt.Fprint(w, "data: {\"choices\":[],\"usage\":{\"prompt_tokens\":10,\"completion_tokens\":5}}\n\n")
			fmt.Fprint(w, "data: [DONE]\n\n")
			return
		}
		fmt.Fprint(w, "data: {\"choices\":[{\"delta\":{\"content\":\"The answer is 2.\"}}]}\n\n")
		fmt.Fprint(w, "data: {\"choices\":[],\"usage\":{\"prompt_tokens\":20,\"completion_tokens\":3}}\n\n")
		fmt.Fprint(w, "data: [DONE]\n\n")
	}))
	defer server.Close()

	model := llm.NewOpenAIChat(server.URL, "key", "model")
	a := &agent.Agent{
		Model: model, Tools: []agent.ToolBinding{tools.Calculator()}, ContextWindow: 32000,
	}
	var tokens []string
	var steps []string
	messages, err := a.Run(
		context.Background(),
		[]llm.ChatMessage{{Role: "user", Content: "What is 1+1?"}},
		func(token string) { tokens = append(tokens, token) },
		func(step string) { steps = append(steps, step) },
		nil,
	)
	if err != nil {
		t.Fatal(err)
	}
	if got := strings.Join(tokens, ""); got != "Let me calculate. The answer is 2." {
		t.Errorf("streamed %q, want only the model's text", got)
	}
	if len(steps) != 1 || !strings.Contains(steps[0], "calculator") || !strings.Contains(steps[0], "1+1") {
		t.Errorf("steps = %q", steps)
	}
	if len(messages) != 4 {
		t.Fatalf("got %d messages, want 4: %+v", len(messages), messages)
	}
	if len(messages[1].ToolCalls) != 1 || messages[1].ToolCalls[0].ID != "call_1" {
		t.Errorf("assistant tool calls = %+v", messages[1].ToolCalls)
	}
	if messages[2].Role != "tool" || messages[2].ToolCallID != "call_1" || messages[2].Content != "2" {
		t.Errorf("tool message = %+v", messages[2])
	}
	if messages[3].Content != "The answer is 2." {
		t.Errorf("final message = %+v", messages[3])
	}
	want := agent.TokenUsage{InputTokens: 30, OutputTokens: 8, ContextTokens: 23}
	if a.Tokens != want {
		t.Errorf("tokens = %+v, want %+v", a.Tokens, want)
	}
}

func writeEvent(w http.ResponseWriter, event string) {
	fmt.Fprintf(w, "data: %s\n\n", event)
}

func writeText(w http.ResponseWriter, text string) {
	writeEvent(w, fmt.Sprintf(`{"choices":[{"delta":{"content":%q}}]}`, text))
}

func writeToolCall(w http.ResponseWriter, index int, id, name, args string) {
	writeEvent(w, fmt.Sprintf(
		`{"choices":[{"delta":{"tool_calls":[{"index":%d,"id":%q,"type":"function","function":{"name":%q,"arguments":%q}}]}}]}`,
		index, id, name, args,
	))
}

func writeDone(w http.ResponseWriter) {
	fmt.Fprint(w, "data: [DONE]\n\n")
}

func TestAgentAnswersEveryParallelToolCall(t *testing.T) {
	var requests int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "text/event-stream")
		if atomic.AddInt32(&requests, 1) == 1 {
			writeToolCall(w, 0, "call_1", "calculator", `{"expression":"1+1"}`)
			writeToolCall(w, 1, "call_2", "calculator", `{"expression":"2+2"}`)
			writeDone(w)
			return
		}
		writeText(w, "The answers are 2 and 4.")
		writeDone(w)
	}))
	defer server.Close()

	a := &agent.Agent{
		Model: llm.NewOpenAIChat(server.URL, "key", "model"),
		Tools: []agent.ToolBinding{tools.Calculator()}, ContextWindow: 32000,
	}
	messages, err := a.Run(
		context.Background(),
		[]llm.ChatMessage{{Role: "user", Content: "What are 1+1 and 2+2?"}},
		nil, nil, nil,
	)
	if err != nil {
		t.Fatal(err)
	}
	if len(messages) != 5 {
		t.Fatalf("got %d messages, want 5: %+v", len(messages), messages)
	}
	for i, want := range []struct{ id, content string }{
		{"call_1", "2"}, {"call_2", "4"},
	} {
		message := messages[2+i]
		if message.Role != "tool" || message.ToolCallID != want.id || message.Content != want.content {
			t.Errorf("tool message %d = %+v, want %s for %s", i, message, want.content, want.id)
		}
	}
}

func TestAgentTellsTheModelWhenItNamesAMissingTool(t *testing.T) {
	var requests int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "text/event-stream")
		if atomic.AddInt32(&requests, 1) == 1 {
			writeToolCall(w, 0, "call_9", "make_coffee", "{}")
			writeDone(w)
			return
		}
		writeText(w, "I can't do that.")
		writeDone(w)
	}))
	defer server.Close()

	a := &agent.Agent{
		Model: llm.NewOpenAIChat(server.URL, "key", "model"),
		Tools: []agent.ToolBinding{tools.Calculator()}, ContextWindow: 32000,
	}
	var steps []string
	messages, err := a.Run(
		context.Background(),
		[]llm.ChatMessage{{Role: "user", Content: "Make me a coffee."}},
		nil,
		func(step string) { steps = append(steps, step) },
		nil,
	)
	if err != nil {
		t.Fatal(err)
	}
	if len(steps) != 1 || !strings.Contains(steps[0], "make_coffee") {
		t.Errorf("steps = %q", steps)
	}
	if len(messages) != 4 {
		t.Fatalf("got %d messages, want 4: %+v", len(messages), messages)
	}
	toolMessage := messages[2]
	if toolMessage.Role != "tool" || toolMessage.ToolCallID != "call_9" {
		t.Fatalf("tool message = %+v", toolMessage)
	}
	if !strings.Contains(toolMessage.Content, "no tool called make_coffee") || !toolMessage.Failed {
		t.Errorf("tool message = %+v, want the missing tool reported as a failed call", toolMessage)
	}
}

func TestAgentAsksBeforeAConfirmedToolRuns(t *testing.T) {
	ran := false
	deploy := agent.ToolBinding{
		NeedsConfirmation: true,
		Definition: llm.Tool{Type: "function", Function: llm.ToolFunction{
			Name: "deploy", Description: "Deploy the app.",
			Parameters: map[string]any{"type": "object", "properties": map[string]any{
				"environment": map[string]any{"type": "string"},
			}},
		}},
		Run: func(context.Context, *agent.AgentContext, map[string]any) (string, error) {
			ran = true
			return "deployed", nil
		},
	}

	var requests int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "text/event-stream")
		if atomic.AddInt32(&requests, 1) == 1 {
			writeToolCall(w, 0, "call_1", "deploy", `{"environment":"production"}`)
			writeDone(w)
			return
		}
		writeText(w, "Okay, I won't.")
		writeDone(w)
	}))
	defer server.Close()

	a := &agent.Agent{
		Model: llm.NewOpenAIChat(server.URL, "key", "model"),
		Tools: []agent.ToolBinding{deploy}, ContextWindow: 32000,
		Confirm: func(_ context.Context, _ llm.ToolCall, args map[string]any) (bool, error) {
			if args["environment"] != "production" {
				t.Errorf("args = %v, want the model's", args)
			}
			return false, nil
		},
	}
	messages, err := a.Run(
		context.Background(),
		[]llm.ChatMessage{{Role: "user", Content: "Deploy it."}},
		nil, nil, nil,
	)
	if err != nil {
		t.Fatal(err)
	}
	if ran {
		t.Error("the tool ran after the user cancelled it")
	}
	if len(messages) != 4 {
		t.Fatalf("got %d messages, want 4: %+v", len(messages), messages)
	}
	if message := messages[2]; !strings.Contains(message.Content, "cancelled") {
		t.Errorf("tool message = %+v, want the cancellation", message)
	}
}
