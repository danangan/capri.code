// Package chats stores chats and runs their replies.
package chats

import "github.com/danangrahma/capri-backend-go/internal/capri/core"

const MaxTitleChars = 80

type ReplyStatus string

const (
	ReplySuccess     ReplyStatus = "success"
	ReplyFailed      ReplyStatus = "failed"
	ReplyInterrupted ReplyStatus = "interrupted"
)

type ChatRepos struct {
	Repos      []string
	BaseBranch string
}

type NewChat struct {
	ChatRepos
	Message string
	Model   string
}

// ChatContext is what the agent needs to reply in a chat.
type ChatContext struct {
	ChatID     string
	Repo       *string
	Repos      []string
	BaseBranch *string
	Model      string
	// History is the agent's messages, including tool calls, from its earlier replies.
	History []core.ChatMessage
	// NewMessages are messages the history doesn't cover: those of failed replies.
	NewMessages []core.ChatMessage
}
