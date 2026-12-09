package agent

import (
	"context"
	"fmt"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/llm"
)

// Per message in the summarizer's transcript. Tool output can be re-run, so it gets less.
const (
	summaryToolChars    = 2000
	summaryMessageChars = 6000
)

// A summary aims for a sixteenth of the window, and is cut at an eighth. With the newest
// quarter kept, a longer one would bring the conversation back to the half that starts
// summarizing.
const (
	summaryTargetShare = 16
	summaryMaxShare    = 8
	minSummaryTokens   = 256
)

const summaryPrompt = "Summarize the conversation so far for an AI agent that continues it. Keep the user's goal, decisions, files changed, commands run and their outcomes, and anything unfinished. Only state what the transcript shows. Messages in it may be cut short, so don't fill in file contents, command output or results you can't see. Name the files and commands to re-read or re-run for details. Use at most about %d words, and fewer if the transcript needs less. Don't add new instructions."

// summaryWords is the summary's target, at about 3 words per 4 tokens.
func summaryWords(contextWindow int) int {
	return max(contextWindow/summaryTargetShare, minSummaryTokens) * 3 / 4
}

const summaryHeader = "[Summary of the earlier conversation. It leaves out file contents and tool output: re-read or re-run anything you need exactly.]\n\n"

// summarizeIfNeeded replaces the older messages with a summary once they fill half the
// context window, keeping the newest quarter as they are.
func (a *Agent) summarizeIfNeeded(ctx context.Context, messages []llm.ChatMessage) []llm.ChatMessage {
	if a.ContextWindow <= 0 || estimateTokens(messages)+len(a.SystemPrompt)/2 < a.ContextWindow/2 {
		return messages
	}
	keepTokens := a.ContextWindow / 4
	kept := 0
	start := len(messages)
	for start > 0 {
		messageTokens := estimateTokens(messages[start-1 : start])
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
	// Tool results must follow the call that asked for them
	for start < len(messages) && start > from && messages[start].Role == "tool" {
		start--
	}
	if start <= from {
		return messages
	}
	summary := a.summarize(ctx, messages[from:start])
	if summary == "" {
		return messages
	}
	out := make([]llm.ChatMessage, 0, len(messages)-start+from+1)
	out = append(out, messages[:from]...)
	out = append(out, llm.ChatMessage{Role: "assistant", Name: "summary", Content: summaryHeader + summary})
	out = append(out, messages[start:]...)
	return out
}

func (a *Agent) summarize(ctx context.Context, messages []llm.ChatMessage) string {
	// maxChars is about half the window, at 2 characters per token, so the request fits
	answer, usage, err := a.Model.Complete(ctx, []llm.ChatMessage{
		{Role: "system", Content: fmt.Sprintf(summaryPrompt, summaryWords(a.ContextWindow))},
		{Role: "user", Content: summaryTranscript(messages, a.ContextWindow)},
	}, nil, "")
	a.Tokens.add(usage)
	if err != nil {
		return ""
	}
	// estimateTokens counts 2 characters per token
	maxChars := max(a.ContextWindow/summaryMaxShare, minSummaryTokens) * 2
	return clip(strings.TrimSpace(answer.Content), maxChars)
}

// summaryTranscript shortens each message, then leaves out the oldest ones until it fits
// in maxChars. An earlier summary is always kept, since it covers everything before it.
func summaryTranscript(messages []llm.ChatMessage, maxChars int) string {
	entries := make([]string, len(messages))
	for i, message := range messages {
		limit := summaryMessageChars
		if message.Role == "tool" {
			limit = summaryToolChars
		}
		var entry strings.Builder
		fmt.Fprintf(&entry, "%s: %s\n", message.Role, clip(message.Content, limit))
		for _, call := range message.ToolCalls {
			fmt.Fprintf(&entry, "tool call %s(%s)\n", call.Name, clip(call.Args, summaryToolChars))
		}
		entries[i] = entry.String()
	}

	var pinned string
	if len(messages) > 0 && messages[0].Name == "summary" {
		pinned, entries = entries[0], entries[1:]
	}
	total := len(pinned)
	first := len(entries)
	for first > 0 && total+len(entries[first-1]) <= maxChars {
		total += len(entries[first-1])
		first--
	}
	if first == len(entries) && first > 0 {
		first--
	}
	var transcript strings.Builder
	transcript.WriteString(pinned)
	if first > 0 {
		fmt.Fprintf(&transcript, "[%d earlier messages left out]\n", first)
	}
	for _, entry := range entries[first:] {
		transcript.WriteString(entry)
	}
	return transcript.String()
}

func clip(text string, maxChars int) string {
	if len(text) <= maxChars {
		return text
	}
	head := maxChars / 2
	return fmt.Sprintf("%s\n[... %d characters cut ...]\n%s", strings.ToValidUTF8(text[:head], ""),
		len(text)-maxChars, strings.ToValidUTF8(text[len(text)-(maxChars-head):], ""))
}
