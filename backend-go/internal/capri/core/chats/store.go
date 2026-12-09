package chats

import (
	"context"
	"database/sql"
	"encoding/json"

	"github.com/danangrahma/capri-backend-go/internal/capri/core"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/db"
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
	chatID := db.UUID()
	createdAt := db.Now()
	repo := any(nil)
	if len(repos) > 0 {
		repo = repos[0]
	} else {
		baseBranch = ""
	}
	var branch any
	if baseBranch != "" {
		branch = baseBranch
	}
	_, err := s.Engine.DB.ExecContext(context.Background(), `
		INSERT INTO chats (id, title, repo, repos, base_branch, model, created_at, updated_at)
		VALUES (?, ?, ?, ?, ?, ?, ?, ?)`,
		chatID, defaultTitle(message), repo, db.MarshalJSON(repos), branch, model, createdAt, createdAt,
	)
	return chatID, err
}

func (s *ChatStore) GetContext(chatID string) (*ChatContext, error) {
	var repo, baseBranch sql.NullString
	var reposText, historyText string
	var model string
	err := s.Engine.DB.QueryRowContext(context.Background(), `
		SELECT repo, repos, base_branch, model, history FROM chats WHERE id = ?`, chatID,
	).Scan(&repo, &reposText, &baseBranch, &model, &historyText)
	if err == sql.ErrNoRows {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	var repos []string
	_ = json.Unmarshal([]byte(reposText), &repos)
	if repos == nil {
		repos = []string{}
	}
	var history []core.ChatMessage
	_ = json.Unmarshal([]byte(historyText), &history)
	if history == nil {
		history = []core.ChatMessage{}
	}
	rows, err := s.QueryRows(context.Background(), `
		SELECT role, content FROM chat_messages
		WHERE chat_id = ? AND in_history = 0 ORDER BY id`, chatID)
	if err != nil {
		return nil, err
	}
	newMessages := make([]core.ChatMessage, 0, len(rows))
	for _, row := range rows {
		newMessages = append(newMessages, core.ChatMessage{
			Role: db.String(row, "role"), Content: db.String(row, "content"),
		})
	}
	context := &ChatContext{
		ChatID: chatID, Repos: repos, Model: model,
		History: history, NewMessages: newMessages,
	}
	if repo.Valid {
		value := repo.String
		context.Repo = &value
	}
	if baseBranch.Valid {
		value := baseBranch.String
		context.BaseBranch = &value
	}
	return context, nil
}

// AddReply saves the message and its reply. The history now covers all messages.
func (s *ChatStore) AddReply(chatID, message, content string, steps []string, history []core.ChatMessage) error {
	return s.Session(context.Background(), func(conn *sql.Conn) error {
		if err := addMessages(conn, chatID, message, content, ReplySuccess, steps); err != nil {
			return err
		}
		if _, err := conn.ExecContext(context.Background(),
			`UPDATE chat_messages SET in_history = 1 WHERE chat_id = ?`, chatID); err != nil {
			return err
		}
		_, err := conn.ExecContext(context.Background(),
			`UPDATE chats SET history = ?, updated_at = ? WHERE id = ?`,
			db.MarshalJSON(history), db.Now(), chatID)
		return err
	})
}

func (s *ChatStore) AddFailedReply(chatID, message, errorText string, steps []string, status ReplyStatus) error {
	return s.Session(context.Background(), func(conn *sql.Conn) error {
		if err := addMessages(conn, chatID, message, errorText, status, steps); err != nil {
			return err
		}
		_, err := conn.ExecContext(context.Background(),
			`UPDATE chats SET updated_at = ? WHERE id = ?`, db.Now(), chatID)
		return err
	})
}

// ListChats returns a page of matching chats, latest activity first, and the total.
func (s *ChatStore) ListChats(limit, offset int, search string, hasRepo *bool) (db.Page[db.Row], error) {
	condition, args := db.Contains(search, "title", "repo")
	query := `SELECT id, title, repo, updated_at FROM chats WHERE ` + condition
	if hasRepo != nil {
		if *hasRepo {
			query += ` AND repo IS NOT NULL`
		} else {
			query += ` AND repo IS NULL`
		}
	}
	return s.GetPage(context.Background(), query, args, "updated_at DESC, rowid DESC", limit, offset)
}

func (s *ChatStore) UpdateModel(chatID, model string) (bool, error) {
	return s.updateChat(chatID, "model = ?, updated_at = ?", model, db.Now())
}

func (s *ChatStore) UpdateRepos(chatID string, repos []string, baseBranch string) (bool, error) {
	var repo, branch any
	if len(repos) > 0 {
		repo, branch = repos[0], baseBranch
	} else {
		branch = nil
	}
	return s.updateChat(chatID,
		"repo = ?, repos = ?, base_branch = ?, updated_at = ?",
		repo, db.MarshalJSON(repos), branch, db.Now())
}

func (s *ChatStore) RenameChat(chatID, title string) (bool, error) {
	return s.updateChat(chatID, "title = ?", title)
}

// ReplaceTitle returns false if the title isn't old anymore, e.g. because the user
// renamed the chat.
func (s *ChatStore) ReplaceTitle(chatID, old, new string) (bool, error) {
	result, err := s.Engine.DB.ExecContext(context.Background(),
		`UPDATE chats SET title = ? WHERE id = ? AND title = ?`, new, chatID, old)
	if err != nil {
		return false, err
	}
	return db.RowsChanged(result) > 0, nil
}

func (s *ChatStore) GetChat(chatID string) (map[string]any, error) {
	var repo, baseBranch sql.NullString
	var reposText string
	var chat Chat
	err := s.Engine.DB.QueryRowContext(context.Background(), `
		SELECT id, title, repo, repos, base_branch, model, created_at, updated_at
		FROM chats WHERE id = ?`, chatID,
	).Scan(&chat.ID, &chat.Title, &repo, &reposText, &baseBranch, &chat.Model, &chat.CreatedAt, &chat.UpdatedAt)
	if err == sql.ErrNoRows {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	rows, err := s.QueryRows(context.Background(), `
		SELECT id, role, content, status, steps, created_at
		FROM chat_messages WHERE chat_id = ? ORDER BY id`, chatID)
	if err != nil {
		return nil, err
	}
	messages := make([]map[string]any, 0, len(rows))
	for _, row := range rows {
		var steps []string
		_ = json.Unmarshal([]byte(db.String(row, "steps")), &steps)
		if steps == nil {
			steps = []string{}
		}
		messages = append(messages, map[string]any{
			"id": row["id"], "role": db.String(row, "role"), "content": db.String(row, "content"),
			"status": db.String(row, "status"), "steps": steps, "created_at": db.String(row, "created_at"),
		})
	}
	var repos []string
	_ = json.Unmarshal([]byte(reposText), &repos)
	if repos == nil {
		repos = []string{}
	}
	return map[string]any{
		"id": chat.ID, "title": chat.Title, "repo": nullable(repo), "repos": repos,
		"base_branch": nullable(baseBranch), "model": chat.Model,
		"created_at": chat.CreatedAt, "updated_at": chat.UpdatedAt, "messages": messages,
	}, nil
}

// DeleteChat returns false if the chat doesn't exist.
func (s *ChatStore) DeleteChat(chatID string) (bool, error) {
	deleted := false
	err := s.Session(context.Background(), func(conn *sql.Conn) error {
		result, err := conn.ExecContext(context.Background(), `DELETE FROM chats WHERE id = ?`, chatID)
		if err != nil {
			return err
		}
		if db.RowsChanged(result) == 0 {
			return nil
		}
		deleted = true
		_, err = conn.ExecContext(context.Background(), `DELETE FROM chat_messages WHERE chat_id = ?`, chatID)
		return err
	})
	return deleted, err
}

func addMessages(conn *sql.Conn, chatID, message, content string, status ReplyStatus, steps []string) error {
	if steps == nil {
		steps = []string{}
	}
	time := db.Now()
	if _, err := conn.ExecContext(context.Background(), `
		INSERT INTO chat_messages (chat_id, role, content, status, created_at)
		VALUES (?, 'user', ?, ?, ?)`, chatID, message, ReplySuccess, time); err != nil {
		return err
	}
	_, err := conn.ExecContext(context.Background(), `
		INSERT INTO chat_messages (chat_id, role, content, status, steps, created_at)
		VALUES (?, 'assistant', ?, ?, ?, ?)`, chatID, content, status, db.MarshalJSON(steps), time)
	return err
}

func (s *ChatStore) updateChat(chatID string, setClause string, args ...any) (bool, error) {
	args = append(args, chatID)
	result, err := s.Engine.DB.ExecContext(context.Background(),
		`UPDATE chats SET `+setClause+` WHERE id = ?`, args...)
	if err != nil {
		return false, err
	}
	return db.RowsChanged(result) > 0, nil
}

func nullable(value sql.NullString) any {
	if value.Valid {
		return value.String
	}
	return nil
}
