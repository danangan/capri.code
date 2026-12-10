package llm

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestRequestMessageFillsAnEmptyToolResult(t *testing.T) {
	chat := &OpenAIChat{}
	empty := chat.requestMessage(ChatMessage{Role: "tool", ToolCallID: "call_1"})
	if empty["content"] != "(no output)" {
		t.Fatalf("content = %#v, want (no output)", empty["content"])
	}
	filled := chat.requestMessage(ChatMessage{Role: "tool", ToolCallID: "call_1", Content: "ok"})
	if filled["content"] != "ok" {
		t.Fatalf("content = %#v, want ok", filled["content"])
	}
}

func TestRequestMessageLeavesNameOffAToolResult(t *testing.T) {
	chat := &OpenAIChat{}
	message := chat.requestMessage(ChatMessage{Role: "tool", ToolCallID: "call_1", Name: "run", Content: "ok"})
	if _, ok := message["name"]; ok {
		t.Fatalf("message = %#v, want no name", message)
	}
}

func TestErrorNamesTheServerStatusAndModel(t *testing.T) {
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
	host := strings.TrimPrefix(server.URL, "http://")
	want := "the LLM server (" + host + ") returned HTTP 400 for model some-model: Upstream request failed"
	if err.Error() != want {
		t.Fatalf("err = %q, want %q", err.Error(), want)
	}
}
