package agent

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/llm"
)

func TestSummaryTranscriptKeepsTheEarlierSummaryAndTheNewestMessages(t *testing.T) {
	messages := []llm.ChatMessage{{Role: "assistant", Name: "summary", Content: "earlier work"}}
	for i := 0; i < 50; i++ {
		messages = append(messages, llm.ChatMessage{Role: "tool", Content: strings.Repeat("x", 5000)})
	}
	messages = append(messages, llm.ChatMessage{Role: "user", Content: "newest"})

	transcript := summaryTranscript(messages, 20000)
	if !strings.HasPrefix(transcript, "assistant: earlier work") {
		t.Errorf("earlier summary dropped: %.80s", transcript)
	}
	if !strings.HasSuffix(transcript, "user: newest\n") {
		t.Error("newest message dropped")
	}
	if !strings.Contains(transcript, "earlier messages left out") {
		t.Error("doesn't say messages were left out")
	}
	if len(transcript) > 20000+100 {
		t.Errorf("transcript is %d characters", len(transcript))
	}
}

func TestSummaryTranscriptKeepsTheNewestMessageEvenIfTooLong(t *testing.T) {
	transcript := summaryTranscript([]llm.ChatMessage{{Role: "user", Content: "only"}}, 1)
	if !strings.Contains(transcript, "user: only") {
		t.Errorf("got %q", transcript)
	}
}

func TestSummarizeDoesntSplitAToolCallFromItsResults(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_ = json.NewEncoder(w).Encode(map[string]any{
			"choices": []map[string]any{{"message": map[string]any{"role": "assistant", "content": "the summary"}}},
		})
	}))
	defer server.Close()

	agent := &Agent{Model: llm.NewOpenAIChat(server.URL, "key", "model"), ContextWindow: 4000, KeepFirst: true}
	messages := []llm.ChatMessage{
		{Role: "user", Content: "the task"},
		{Role: "assistant", Content: strings.Repeat("a", 3000)},
		{Role: "assistant", ToolCalls: []llm.ToolCall{{ID: "1", Name: "run_command"}, {ID: "2", Name: "run_command"}}},
		{Role: "tool", ToolCallID: "1", Content: strings.Repeat("b", 1200)},
		{Role: "tool", ToolCallID: "2", Content: strings.Repeat("c", 900)},
	}

	got := agent.summarizeIfNeeded(context.Background(), messages)
	if got[0].Content != "the task" {
		t.Error("the task wasn't kept")
	}
	if got[1].Name != "summary" || !strings.HasSuffix(got[1].Content, "the summary") {
		t.Fatalf("no summary: %+v", got[1])
	}
	if got[2].Role != "assistant" || len(got[2].ToolCalls) != 2 {
		t.Errorf("kept messages start with %q, not the tool call", got[2].Role)
	}
	if len(got) != 5 {
		t.Errorf("got %d messages, want 5", len(got))
	}
}

func TestRunCountsStreamedUsageAndTheContext(t *testing.T) {
	var asked bool
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var body map[string]any
		_ = json.NewDecoder(r.Body).Decode(&body)
		options, _ := body["stream_options"].(map[string]any)
		asked = options["include_usage"] == true
		w.Header().Set("Content-Type", "text/event-stream")
		_, _ = w.Write([]byte("data: {\"choices\":[{\"delta\":{\"content\":\"hi\"}}]}\n\n" +
			"data: {\"choices\":[],\"usage\":{\"prompt_tokens\":120,\"completion_tokens\":7}}\n\n" +
			"data: [DONE]\n\n"))
	}))
	defer server.Close()

	agent := &Agent{Model: llm.NewOpenAIChat(server.URL, "key", "model"), ContextWindow: 100000}
	if _, err := agent.Run(context.Background(), []llm.ChatMessage{{Role: "user", Content: "hello"}}, nil, nil, nil); err != nil {
		t.Fatal(err)
	}
	if !asked {
		t.Error("didn't ask the server for usage")
	}
	want := TokenUsage{InputTokens: 120, OutputTokens: 7, ContextTokens: 127}
	if agent.Tokens != want {
		t.Errorf("tokens = %+v, want %+v", agent.Tokens, want)
	}
}

func TestSummaryLengthFollowsTheContextWindow(t *testing.T) {
	var prompt string
	summary := strings.Repeat("word ", 20000)
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var body struct {
			Messages []struct{ Content string } `json:"messages"`
		}
		_ = json.NewDecoder(r.Body).Decode(&body)
		prompt = body.Messages[0].Content
		_ = json.NewEncoder(w).Encode(map[string]any{
			"choices": []map[string]any{{"message": map[string]any{"role": "assistant", "content": summary}}},
		})
	}))
	defer server.Close()

	for _, window := range []int{32000, 200000} {
		agent := &Agent{Model: llm.NewOpenAIChat(server.URL, "key", "model"), ContextWindow: window}
		got := agent.summarize(context.Background(), []llm.ChatMessage{{Role: "user", Content: "hi"}})
		words := window / summaryTargetShare * 3 / 4
		if !strings.Contains(prompt, fmt.Sprintf("at most about %d words", words)) {
			t.Errorf("window %d: prompt doesn't ask for %d words", window, words)
		}
		// Cut at an eighth of the window, plus the marker
		if limit := window / summaryMaxShare * 2; len(got) > limit+100 {
			t.Errorf("window %d: summary is %d characters, over %d", window, len(got), limit)
		}
	}
	if words := summaryWords(1000); words != minSummaryTokens*3/4 {
		t.Errorf("small window asks for %d words", words)
	}
}
