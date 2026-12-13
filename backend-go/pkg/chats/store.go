package chats

import (
	"context"

	"gorm.io/gorm"

	"github.com/danangan/capri/backend-go/pkg/db"
	"github.com/danangan/capri/backend-go/pkg/llm"
)

func defaultTitle(message string) string {
	first := message
	if index := indexByte(message, '\n'); index >= 0 {
		first = message[:index]
	}
	runes := []rune(first)
	if len(runes) > MaxTitleChars {
		first = string(runes[:MaxTitleChars])
	}
	return first
}

func indexByte(text string, b byte) int {
	for i := 0; i < len(text); i++ {
		if text[i] == b {
			return i
		}
	}
	return -1
}

// ChatStore stores chats and their messages.
type ChatStore struct {
	*db.BaseStore
}

func NewChatStore(path string) (*ChatStore, error) {
	store, err := db.NewBaseStore(path)
	if err != nil {
		return nil, err
	}
	return &ChatStore{BaseStore: store}, nil
}

// CreateChat adds a chat without the message, which ChatService.Reply adds.
func (s *ChatStore) CreateChat(message string, repos []string, baseBranch, model string) (string, error) {
	createdAt := db.Now()
	chat := Chat{
		ID: db.UUID(), Title: defaultTitle(message), Repos: orEmpty(repos), Model: model,
		History: []llm.ChatMessage{}, CreatedAt: createdAt, UpdatedAt: createdAt,
	}
	if len(repos) > 0 {
		chat.Repo = &repos[0]
		if baseBranch != "" {
			chat.BaseBranch = &baseBranch
		}
	}
	return chat.ID, s.DB.Omit("Messages").Create(&chat).Error
}

func (s *ChatStore) GetContext(ctx context.Context, chatID string) (*ChatContext, error) {
	var chat Chat
	if found, err := db.Found(&chat, s.DB.WithContext(ctx).Take(&chat, "id = ?", chatID).Error); err != nil || found == nil {
		return nil, err
	}
	var messages []ChatMessage
	if err := s.DB.WithContext(ctx).Select("role", "content").Where("chat_id = ? AND in_history = 0", chatID).
		Order("id").Find(&messages).Error; err != nil {
		return nil, err
	}
	newMessages := make([]llm.ChatMessage, 0, len(messages))
	for _, message := range messages {
		newMessages = append(newMessages, llm.ChatMessage{Role: message.Role, Content: message.Content})
	}
	return &ChatContext{
		ChatID: chatID, Repo: chat.Repo, Repos: chat.Repos, BaseBranch: chat.BaseBranch,
		Model: chat.Model, History: chat.History, NewMessages: newMessages,
	}, nil
}

// AddReply saves the message and its reply. The history now covers all messages.
func (s *ChatStore) AddReply(chatID, message, content string, steps []string, history []llm.ChatMessage) error {
	return s.Session(context.Background(), func(tx *gorm.DB) error {
		if err := addMessages(tx, chatID, message, content, ReplySuccess, steps); err != nil {
			return err
		}
		if err := tx.Model(&ChatMessage{}).Where("chat_id = ?", chatID).
			Update("in_history", true).Error; err != nil {
			return err
		}
		return tx.Model(&Chat{}).Where("id = ?", chatID).Updates(map[string]any{
			"history": db.JSON(history), "updated_at": db.Now(),
		}).Error
	})
}

func (s *ChatStore) AddFailedReply(chatID, message, errorText string, steps []string, status ReplyStatus) error {
	return s.Session(context.Background(), func(tx *gorm.DB) error {
		if err := addMessages(tx, chatID, message, errorText, status, steps); err != nil {
			return err
		}
		return tx.Model(&Chat{}).Where("id = ?", chatID).Update("updated_at", db.Now()).Error
	})
}

// AddUsage adds model calls' tokens. A context of 0 keeps the saved one.
func (s *ChatStore) AddUsage(chatID string, inputTokens, outputTokens, contextTokens int) error {
	values := map[string]any{
		"input_tokens":  gorm.Expr("input_tokens + ?", inputTokens),
		"output_tokens": gorm.Expr("output_tokens + ?", outputTokens),
	}
	if contextTokens > 0 {
		values["context_tokens"] = contextTokens
	}
	return s.DB.Model(&Chat{}).Where("id = ?", chatID).Updates(values).Error
}

// previewExpr is the start of a chat's latest message that isn't an error. Lists only
// show one line of it.
var previewExpr = `(SELECT substr(content, 1, 200) FROM chat_messages
	WHERE chat_messages.chat_id = chats.id AND content != '' AND status = '` + string(ReplySuccess) + `'
	ORDER BY chat_messages.id DESC LIMIT 1) AS preview`

// ListChats returns a page of matching chats, latest activity first, and the total.
func (s *ChatStore) ListChats(ctx context.Context, limit, offset int, search string, hasRepo *bool, pinned *bool) (db.Page[ChatSummary], error) {
	// `repos` holds the whole list as JSON text, so a substring match finds the
	// chat by any configured repository, not only by the first one (#168).
	condition, args := db.Contains(search, "title", "repo", "repos")
	query := s.DB.WithContext(ctx).Model(&Chat{}).
		Select("id, title, repo, pinned, pinned_at, updated_at, "+previewExpr).
		Where(condition, args...)
	if hasRepo != nil {
		if *hasRepo {
			query = query.Where("repo IS NOT NULL")
		} else {
			query = query.Where("repo IS NULL")
		}
	}
	if pinned != nil {
		query = query.Where("pinned = ?", *pinned)
	}
	return db.GetPage[ChatSummary](query, "updated_at DESC, rowid DESC", limit, offset)
}

func (s *ChatStore) UpdateModel(chatID, model string) (bool, error) {
	return s.updateChat(chatID, map[string]any{"model": model, "updated_at": db.Now()})
}

func (s *ChatStore) UpdateRepos(chatID string, repos []string, baseBranch string) (bool, error) {
	var repo, branch *string
	if len(repos) > 0 {
		repo, branch = &repos[0], &baseBranch
	}
	return s.updateChat(chatID, map[string]any{
		"repo": repo, "repos": db.JSON(orEmpty(repos)), "base_branch": branch, "updated_at": db.Now(),
	})
}

func (s *ChatStore) RenameChat(chatID, title string) (bool, error) {
	return s.updateChat(chatID, map[string]any{"title": title})
}

// SetPinned returns false if the chat doesn't exist.
func (s *ChatStore) SetPinned(chatID string, pinned bool) (bool, error) {
	values := map[string]any{"pinned": pinned, "pinned_at": nil}
	if pinned {
		values["pinned_at"] = db.Now()
	}
	return s.updateChat(chatID, values)
}

// SetPinnedAt updates the pinned order timestamp for a pinned chat.
func (s *ChatStore) SetPinnedAt(chatID string, pinnedAt string) error {
	return s.DB.Model(&Chat{}).Where("id = ? AND pinned = ?", chatID, true).Update("pinned_at", pinnedAt).Error
}

// ReplaceTitle returns false if the title isn't old anymore, e.g. because the user
// renamed the chat.
func (s *ChatStore) ReplaceTitle(chatID, old, new string) (bool, error) {
	result := s.DB.Model(&Chat{}).Where("id = ? AND title = ?", chatID, old).Update("title", new)
	return result.RowsAffected > 0, result.Error
}

// GetChat returns the chat with its messages, or nil if it doesn't exist.
func (s *ChatStore) GetChat(ctx context.Context, chatID string) (*Chat, error) {
	var chat Chat
	err := s.DB.WithContext(ctx).Omit("history").
		Preload("Messages", func(tx *gorm.DB) *gorm.DB { return tx.Order("id") }).
		Take(&chat, "id = ?", chatID).Error
	found, err := db.Found(&chat, err)
	if found != nil && found.Messages == nil {
		found.Messages = []ChatMessage{}
	}
	return found, err
}

// DeleteChat returns false if the chat doesn't exist.
func (s *ChatStore) DeleteChat(chatID string) (bool, error) {
	deleted := false
	err := s.Session(context.Background(), func(tx *gorm.DB) error {
		result := tx.Delete(&Chat{}, "id = ?", chatID)
		if result.Error != nil || result.RowsAffected == 0 {
			return result.Error
		}
		deleted = true
		return tx.Delete(&ChatMessage{}, "chat_id = ?", chatID).Error
	})
	return deleted, err
}

func addMessages(tx *gorm.DB, chatID, message, content string, status ReplyStatus, steps []string) error {
	time := db.Now()
	messages := []ChatMessage{
		{ChatID: chatID, Role: "user", Content: message, Status: ReplySuccess, Steps: []string{}, CreatedAt: time},
		{ChatID: chatID, Role: "assistant", Content: content, Status: status, Steps: orEmpty(steps), CreatedAt: time},
	}
	return tx.Create(&messages).Error
}

func (s *ChatStore) updateChat(chatID string, values map[string]any) (bool, error) {
	result := s.DB.Model(&Chat{}).Where("id = ?", chatID).Updates(values)
	return result.RowsAffected > 0, result.Error
}

func orEmpty[T any](values []T) []T {
	if values == nil {
		return []T{}
	}
	return values
}
