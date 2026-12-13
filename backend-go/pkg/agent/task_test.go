package agent

import (
	"context"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/settings"
)

// A resumed run logs only its new messages: the history it was saved with was already
// logged before the interruption, so logging it again duplicates the whole
// conversation in the run's log.
func TestTaskAgentStartLogsOnlyNewMessagesOnResume(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "text/event-stream")
		fmt.Fprint(w, "data: {\"choices\":[{\"delta\":{\"content\":\"done\"}}]}\n\n")
		fmt.Fprint(w, "data: [DONE]\n\n")
	}))
	defer server.Close()

	history := []llm.ChatMessage{
		{Role: "user", Content: "Task:\nDo the thing"},
		{Role: "assistant", Content: "working"},
		{Role: "tool", Name: "read_file", ToolCallID: "call_1", Content: "a.go"},
	}
	resumed := NewTaskAgent(
		"task-1", "run-1", "model", nil, "Do the thing",
		settings.LLMConfig{APIURL: server.URL, APIKey: "key"}, 0,
		nil, promptTestProvider{}, nil, false, "https://github.com", "https://api.github.com",
		nil, nil, history, nil, nil, nil, true,
	)

	var logs []map[string]any
	_, err := resumed.Start(context.Background(), func() bool { return false },
		func([]llm.ChatMessage) {}, func(log map[string]any) { logs = append(logs, log) })
	if err != nil {
		t.Fatal(err)
	}
	var got []string
	for _, log := range logs {
		got = append(got, fmt.Sprintf("%s:%s", log["type"], log["content"]))
	}
	for _, entry := range got {
		if strings.Contains(entry, "Do the thing") || strings.Contains(entry, "working") || strings.Contains(entry, "a.go") {
			t.Fatalf("resume logged the saved history again: %q", got)
		}
	}
	// The resume notice is new too, so it is logged; only the saved history is not.
	if len(got) != 2 || got[1] != "ai:done" || !strings.Contains(got[0], ResumePrompt) {
		t.Fatalf("logged %q, want the resume notice and the new reply only", got)
	}
}

// A fresh run logs the system prompt first, then the task message and the reply.
func TestTaskAgentStartLogsSystemPromptOnFreshRun(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "text/event-stream")
		fmt.Fprint(w, "data: {\"choices\":[{\"delta\":{\"content\":\"done\"}}]}\n\n")
		fmt.Fprint(w, "data: [DONE]\n\n")
	}))
	defer server.Close()

	fresh := NewTaskAgent(
		"task-1", "run-1", "model", nil, "Do the thing",
		settings.LLMConfig{APIURL: server.URL, APIKey: "key"}, 0,
		nil, promptTestProvider{}, nil, false, "https://github.com", "https://api.github.com",
		nil, nil, nil, nil, nil, nil, true,
	)

	var logs []map[string]any
	_, err := fresh.Start(context.Background(), func() bool { return false },
		func([]llm.ChatMessage) {}, func(log map[string]any) { logs = append(logs, log) })
	if err != nil {
		t.Fatal(err)
	}
	if len(logs) == 0 || logs[0]["type"] != "system" {
		t.Fatalf("first log = %+v, want the system prompt", logs)
	}
	foundTask := false
	for _, log := range logs {
		if content, _ := log["content"].(string); strings.Contains(content, "Do the thing") {
			foundTask = true
		}
	}
	if !foundTask {
		t.Fatalf("the task message wasn't logged: %+v", logs)
	}
}
