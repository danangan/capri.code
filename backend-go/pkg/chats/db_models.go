package chats

import "github.com/danangrahma/capri-backend-go/pkg/llm"

type Chat struct {
	ID         string            `json:"id"`
	Title      string            `json:"title"`
	Repo       *string           `json:"repo"`
	Repos      []string          `json:"repos"`
	BaseBranch *string           `json:"base_branch"`
	Model      string            `json:"model"`
	History    []llm.ChatMessage `json:"history"`
	CreatedAt  string            `json:"created_at"`
	UpdatedAt  string            `json:"updated_at"`
}

type ChatMessage struct {
	ID        int      `json:"id"`
	ChatID    string   `json:"chat_id"`
	Role      string   `json:"role"`
	Content   string   `json:"content"`
	Status    string   `json:"status"`
	Steps     []string `json:"steps"`
	InHistory bool     `json:"in_history"`
	CreatedAt string   `json:"created_at"`
}
