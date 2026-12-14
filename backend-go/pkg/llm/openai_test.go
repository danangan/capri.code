package llm

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/tmc/langchaingo/llms"
)

func TestMessageContentFillsAnEmptyToolResult(t *testing.T) {
	empty := messageContent(ChatMessage{Role: "tool", ToolCallID: "call_1"})
	part, ok := empty.Parts[0].(llms.ToolCallResponse)
	if !ok || part.Content != "(no output)" {
		t.Fatalf("parts = %#v, want (no output)", empty.Parts)
	}
	filled := messageContent(ChatMessage{Role: "tool", ToolCallID: "call_1", Content: "ok"})
	part, ok = filled.Parts[0].(llms.ToolCallResponse)
	if !ok || part.Content != "ok" {
		t.Fatalf("parts = %#v, want ok", filled.Parts)
	}
}

func TestMessageContentKeepsAnAssistantToolCall(t *testing.T) {
	message := messageContent(ChatMessage{Role: "assistant", ToolCalls: []ToolCall{{ID: "call_1", Name: "run", Args: `{"command":"ls"}`}}})
	if len(message.Parts) != 1 {
		t.Fatalf("parts = %#v, want one tool call", message.Parts)
	}
	call, ok := message.Parts[0].(llms.ToolCall)
	if !ok || call.ID != "call_1" || call.FunctionCall.Name != "run" {
		t.Fatalf("part = %#v", message.Parts[0])
	}
}

func TestErrorNamesTheProviderStatusAndModel(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusBadRequest)
		w.Write([]byte(`{"error":{"message":"Upstream request failed"}}`))
	}))
	defer server.Close()
	chat := NewOpenAIChat(server.URL, "key", "some-model")
	_, _, err := chat.Stream(context.Background(), []ChatMessage{{Role: "user", Content: "hi"}}, nil, nil)
	if err == nil {
		t.Fatal("err = nil, want an error")
	}
	want := "the LLM provider returned HTTP 400 for model some-model: Upstream request failed"
	if err.Error() != want {
		t.Fatalf("err = %q, want %q", err.Error(), want)
	}
}

func TestRequestsLeaveTheTemperatureToTheProvider(t *testing.T) {
	var fields map[string]any
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_ = json.NewDecoder(r.Body).Decode(&fields)
		w.Write([]byte(`{"choices":[{"message":{"role":"assistant","content":"hi"}}]}`))
	}))
	defer server.Close()
	chat := NewOpenAIChat(server.URL, "key", "claude/claude-opus-5-5")
	if _, _, err := chat.Complete(context.Background(), []ChatMessage{{Role: "user", Content: "hi"}}, nil, ""); err != nil {
		t.Fatal(err)
	}
	if _, ok := fields["temperature"]; ok || fields["model"] != "claude/claude-opus-5-5" {
		t.Fatalf("body = %v", fields)
	}
}

// dropConnection closes the connection before answering, as a connection the OS kept
// does after the computer sleeps.
func dropConnection(w http.ResponseWriter) {
	connection, _, err := w.(http.Hijacker).Hijack()
	if err != nil {
		panic(err)
	}
	connection.Close()
}

// shortRetryDelay keeps the retry tests quick.
func shortRetryDelay(t *testing.T) {
	previous := transientRetryDelay
	transientRetryDelay = time.Millisecond
	t.Cleanup(func() { transientRetryDelay = previous })
}

func TestStreamRetriesWhenTheConnectionDiesBeforeItAnswers(t *testing.T) {
	shortRetryDelay(t)

	var requests int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if atomic.AddInt32(&requests, 1) == 1 {
			dropConnection(w)
			return
		}
		w.Header().Set("Content-Type", "text/event-stream")
		fmt.Fprint(w, "data: {\"choices\":[{\"delta\":{\"content\":\"hello\"}}]}\n\n")
		fmt.Fprint(w, "data: [DONE]\n\n")
	}))
	defer server.Close()

	chat := NewOpenAIChat(server.URL, "key", "some-model")
	message, _, err := chat.Stream(context.Background(), []ChatMessage{{Role: "user", Content: "hi"}}, nil, nil)
	if err != nil {
		t.Fatalf("err = %v, want nil", err)
	}
	if message.Content != "hello" {
		t.Fatalf("content = %q, want hello", message.Content)
	}
	if sent := atomic.LoadInt32(&requests); sent != 2 {
		t.Fatalf("requests = %d, want 2", sent)
	}
}

func TestStreamDoesNotRetryAfterItStreamedText(t *testing.T) {
	shortRetryDelay(t)

	var requests int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		atomic.AddInt32(&requests, 1)
		w.Header().Set("Content-Type", "text/event-stream")
		fmt.Fprint(w, "data: {\"choices\":[{\"delta\":{\"content\":\"partial\"}}]}\n\n")
		w.(http.Flusher).Flush()
		dropConnection(w)
	}))
	defer server.Close()

	chat := NewOpenAIChat(server.URL, "key", "some-model")
	message, _, err := chat.Stream(context.Background(), []ChatMessage{{Role: "user", Content: "hi"}}, nil, func(string) {})
	if err == nil {
		t.Fatal("err = nil, want an error")
	}
	if message.Content != "partial" {
		t.Fatalf("content = %q, want partial", message.Content)
	}
	if sent := atomic.LoadInt32(&requests); sent != 1 {
		t.Fatalf("requests = %d, want 1", sent)
	}
	if !strings.Contains(err.Error(), "the connection to the LLM gateway failed") {
		t.Fatalf("err = %q, want one that explains the connection failure", err)
	}
}

func TestStreamRetriesACutStreamWhenNoOneSeesTheText(t *testing.T) {
	shortRetryDelay(t)

	var requests int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/event-stream")
		if atomic.AddInt32(&requests, 1) == 1 {
			fmt.Fprint(w, "data: {\"choices\":[{\"delta\":{\"content\":\"partial\"}}]}\n\n")
			w.(http.Flusher).Flush()
			dropConnection(w)
			return
		}
		fmt.Fprint(w, "data: {\"choices\":[{\"delta\":{\"content\":\"complete\"}}]}\n\n")
		fmt.Fprint(w, "data: [DONE]\n\n")
	}))
	defer server.Close()

	chat := NewOpenAIChat(server.URL, "key", "some-model")
	message, _, err := chat.Stream(context.Background(), []ChatMessage{{Role: "user", Content: "hi"}}, nil, nil)
	if err != nil {
		t.Fatalf("err = %v, want nil", err)
	}
	if message.Content != "complete" {
		t.Fatalf("content = %q, want complete", message.Content)
	}
	if sent := atomic.LoadInt32(&requests); sent != 2 {
		t.Fatalf("requests = %d, want 2", sent)
	}
}
