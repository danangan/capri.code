package llm

import "testing"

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
