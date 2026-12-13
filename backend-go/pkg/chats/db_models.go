package chats

import (
	"gorm.io/gorm"

	"github.com/danangan/capri/backend-go/pkg/llm"
)

// Chat has its messages, which the API returns, and the agent's history, which it
// doesn't.
type Chat struct {
	ID         string            `json:"id" gorm:"primaryKey"`
	Title      string            `json:"title"`
	Repo       *string           `json:"repo"`
	Repos      []string          `json:"repos" gorm:"serializer:json"`
	BaseBranch *string           `json:"base_branch"`
	Model      string            `json:"model"`
	Pinned     bool              `json:"pinned"`
	PinnedAt   *string           `json:"pinned_at"`
	History    []llm.ChatMessage `json:"-" gorm:"serializer:json"`
	// Every model call of the chat's replies and title
	InputTokens  int `json:"input_tokens"`
	OutputTokens int `json:"output_tokens"`
	// The conversation's size at the last call
	ContextTokens int `json:"context_tokens"`
	// The model's, which isn't stored
	ContextWindow int           `json:"context_window" gorm:"-"`
	CreatedAt     string        `json:"created_at"`
	UpdatedAt     string        `json:"updated_at"`
	Messages      []ChatMessage `json:"messages" gorm:"foreignKey:ChatID"`
}

func (Chat) TableName() string { return "chats" }

func (c *Chat) AfterFind(*gorm.DB) error {
	if c.Repos == nil {
		c.Repos = []string{}
	}
	if c.History == nil {
		c.History = []llm.ChatMessage{}
	}
	return nil
}

// ChatSummary is a chat in the list.
type ChatSummary struct {
	ID        string  `json:"id"`
	Title     string  `json:"title"`
	Repo      *string `json:"repo"`
	UpdatedAt string  `json:"updated_at"`
	Pinned    bool    `json:"pinned"`
	PinnedAt  *string `json:"pinned_at"`
	// The start of its latest message, for lists.
	Preview *string `json:"preview" gorm:"->"`
}

type ChatMessage struct {
	ID        int         `json:"id" gorm:"primaryKey"`
	ChatID    string      `json:"-"`
	Role      string      `json:"role"`
	Content   string      `json:"content"`
	Status    ReplyStatus `json:"status"`
	Steps     []string    `json:"steps" gorm:"serializer:json"`
	InHistory bool        `json:"-"`
	CreatedAt string      `json:"created_at"`
}

func (ChatMessage) TableName() string { return "chat_messages" }

func (m *ChatMessage) AfterFind(*gorm.DB) error {
	if m.Steps == nil {
		m.Steps = []string{}
	}
	return nil
}
