package router

import (
	"encoding/json"
	"fmt"
	"net/http"
	"strconv"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/chats"
	"github.com/danangan/capri/backend-go/pkg/tasks"
	"github.com/gin-gonic/gin"
)

type chatMessageRequest struct {
	Message string `json:"message"`
}

type chatReposRequest struct {
	Repos      []string `json:"repos"`
	BaseBranch string   `json:"base_branch"`
}

type chatRequest struct {
	Message    string   `json:"message"`
	Repo       *string  `json:"repo"`
	Repos      []string `json:"repos"`
	BaseBranch string   `json:"base_branch"`
	Model      string   `json:"model"`
}

type chatTitleRequest struct {
	Title string `json:"title"`
}

type confirmationRequest struct {
	Confirmed bool `json:"confirmed"`
}

type bulkDeleteChatRequest struct {
	IDs []string `json:"ids"`
}

type bulkDeleteChatResult struct {
	// Always empty, since deleting stops a reply in progress. Tasks' bulk delete keeps
	// running ones, and the UI reads both the same way.
	Kept []string `json:"kept"`
}

func trimMessage(value string) (string, bool) {
	trimmed := strings.TrimSpace(value)
	return trimmed, trimmed != ""
}

func validateRepos(c *gin.Context, repos []string) bool {
	for _, repo := range repos {
		if !tasks.ValidRepo(repo) {
			WriteValidation(c, "repo must be owner/name")
			return false
		}
	}
	return true
}

// AddChatRoutes serves /chats. Replies stream as OpenAI
// chat.completion.chunk server-sent events, see ChatService.Reply.
func AddChatRoutes(r gin.IRoutes, service *chats.ChatService) {
	r.POST("/chats", func(c *gin.Context) {
		var body chatRequest
		if !DecodeJSON(c, &body) {
			return
		}
		message, ok := trimMessage(body.Message)
		if !ok {
			WriteValidation(c, "message must not be empty")
			return
		}
		repos := body.Repos
		if len(repos) == 0 && body.Repo != nil {
			repos = []string{*body.Repo}
		}
		if !validateRepos(c, repos) {
			return
		}
		if strings.TrimSpace(body.Model) == "" {
			WriteValidation(c, "model must not be empty")
			return
		}
		baseBranch := strings.TrimSpace(body.BaseBranch)
		if baseBranch == "" {
			baseBranch = "main"
		}
		events, err := service.CreateChat(c.Request.Context(), chats.NewChat{
			ChatRepos: chats.ChatRepos{Repos: repos, BaseBranch: baseBranch},
			Message:   message, Model: strings.TrimSpace(body.Model),
		})
		if err != nil {
			writeChatError(c, err)
			return
		}
		streamChatEvents(c, events)
	})

	r.GET("/chats", func(c *gin.Context) {
		limit, offset, ok := pagination(c)
		if !ok {
			return
		}
		search := c.Query("search")
		if len(search) > 200 {
			WriteValidation(c, "search must be at most 200 characters")
			return
		}
		var hasRepo *bool
		if raw := c.Query("has_repo"); raw != "" {
			value, err := strconv.ParseBool(raw)
			if err != nil {
				WriteValidation(c, "has_repo must be a boolean")
				return
			}
			hasRepo = &value
		}
		var pinned *bool
		if raw := c.Query("pinned"); raw != "" {
			value, err := strconv.ParseBool(raw)
			if err != nil {
				WriteValidation(c, "pinned must be a boolean")
				return
			}
			pinned = &value
		}
		page, err := service.ListChats(c.Request.Context(), limit, offset, strings.TrimSpace(search), hasRepo, pinned)
		if err != nil {
			WriteInternalError(c, err)
			return
		}
		WriteJSON(c, http.StatusOK, page)
	})

	r.GET("/chats/:chat_id", func(c *gin.Context) {
		chat, err := service.GetChat(c.Request.Context(), c.Param("chat_id"))
		if err != nil {
			WriteInternalError(c, err)
			return
		}
		if chat == nil {
			WriteError(c, http.StatusNotFound, "Chat not found")
			return
		}
		WriteJSON(c, http.StatusOK, chat)
	})

	r.PATCH("/chats/:chat_id/model", func(c *gin.Context) {
		model := strings.TrimSpace(c.Query("model"))
		if model == "" {
			WriteValidation(c, "model must not be empty")
			return
		}
		chat, err := service.UpdateModel(c.Request.Context(), c.Param("chat_id"), model)
		if err != nil {
			WriteInternalError(c, err)
			return
		}
		if chat == nil {
			WriteError(c, http.StatusNotFound, "Chat not found")
			return
		}
		WriteJSON(c, http.StatusOK, chat)
	})

	r.PATCH("/chats/:chat_id/repos", func(c *gin.Context) {
		var body chatReposRequest
		if !DecodeJSON(c, &body) {
			return
		}
		if !validateRepos(c, body.Repos) {
			return
		}
		baseBranch := strings.TrimSpace(body.BaseBranch)
		if baseBranch == "" {
			baseBranch = "main"
		}
		chat, err := service.UpdateRepos(c.Request.Context(), c.Param("chat_id"), chats.ChatRepos{Repos: body.Repos, BaseBranch: baseBranch})
		if err != nil {
			WriteInternalError(c, err)
			return
		}
		if chat == nil {
			WriteError(c, http.StatusNotFound, "Chat not found")
			return
		}
		WriteJSON(c, http.StatusOK, chat)
	})

	r.POST("/chats/:chat_id/pin", func(c *gin.Context) {
		chat, err := service.SetPinned(c.Request.Context(), c.Param("chat_id"), true)
		writeChatResult(c, chat, err)
	})

	r.POST("/chats/:chat_id/unpin", func(c *gin.Context) {
		chat, err := service.SetPinned(c.Request.Context(), c.Param("chat_id"), false)
		writeChatResult(c, chat, err)
	})

	r.PATCH("/chats/:chat_id/title", func(c *gin.Context) {
		var body chatTitleRequest
		if !DecodeJSON(c, &body) {
			return
		}
		title, ok := trimMessage(body.Title)
		if !ok || len(title) > chats.MaxTitleChars {
			WriteValidation(c, fmt.Sprintf("title must be between 1 and %d characters", chats.MaxTitleChars))
			return
		}
		chat, err := service.RenameChat(c.Request.Context(), c.Param("chat_id"), title)
		if err != nil {
			WriteInternalError(c, err)
			return
		}
		if chat == nil {
			WriteError(c, http.StatusNotFound, "Chat not found")
			return
		}
		WriteJSON(c, http.StatusOK, chat)
	})

	r.POST("/chats/:chat_id/messages", func(c *gin.Context) {
		var body chatMessageRequest
		if !DecodeJSON(c, &body) {
			return
		}
		message, ok := trimMessage(body.Message)
		if !ok {
			WriteValidation(c, "message must not be empty")
			return
		}
		events, err := service.Reply(c.Request.Context(), c.Param("chat_id"), message)
		if err != nil {
			writeChatError(c, err)
			return
		}
		streamChatEvents(c, events)
	})

	r.POST("/chats/:chat_id/confirmations/:confirmation_id", func(c *gin.Context) {
		var body confirmationRequest
		if !DecodeJSON(c, &body) {
			return
		}
		if !service.Confirm(c.Param("chat_id"), c.Param("confirmation_id"), body.Confirmed) {
			WriteError(c, http.StatusNotFound, "Confirmation not found")
			return
		}
		c.Status(http.StatusNoContent)
	})

	r.POST("/chats/bulk-delete", func(c *gin.Context) {
		var body bulkDeleteChatRequest
		if !DecodeJSON(c, &body) {
			return
		}
		if len(body.IDs) < 1 || len(body.IDs) > 100 {
			WriteValidation(c, "ids must have between 1 and 100 items")
			return
		}
		seen := map[string]bool{}
		for _, chatID := range body.IDs {
			if seen[chatID] {
				continue
			}
			seen[chatID] = true
			if _, err := service.DeleteChat(chatID); err != nil {
				WriteInternalError(c, err)
				return
			}
		}
		WriteJSON(c, http.StatusOK, bulkDeleteChatResult{Kept: []string{}})
	})

	r.DELETE("/chats/:chat_id", func(c *gin.Context) {
		deleted, err := service.DeleteChat(c.Param("chat_id"))
		if err != nil {
			WriteInternalError(c, err)
			return
		}
		if !deleted {
			WriteError(c, http.StatusNotFound, "Chat not found")
			return
		}
		c.Status(http.StatusNoContent)
	})
}

func writeChatResult(c *gin.Context, chat *chats.Chat, err error) {
	if err != nil {
		WriteInternalError(c, err)
		return
	}
	if chat == nil {
		WriteError(c, http.StatusNotFound, "Chat not found")
		return
	}
	WriteJSON(c, http.StatusOK, chat)
}

func writeChatError(c *gin.Context, err error) {
	switch err.(type) {
	case *chats.ChatBusyError:
		WriteError(c, http.StatusConflict, "Wait for the current reply to finish")
	case *chats.ChatNotFoundError:
		WriteError(c, http.StatusNotFound, "Chat not found")
	default:
		WriteInternalError(c, err)
	}
}

func streamChatEvents(c *gin.Context, events <-chan map[string]any) {
	c.Header("Content-Type", "text/event-stream")
	c.Header("Cache-Control", "no-cache")
	c.Status(http.StatusOK)
	w := c.Writer
	for event := range events {
		data, err := json.Marshal(event)
		if err != nil {
			continue
		}
		fmt.Fprintf(w, "data: %s\n\n", data)
		w.Flush()
	}
	fmt.Fprint(w, "data: [DONE]\n\n")
	w.Flush()
}

func pagination(c *gin.Context) (int, int, bool) {
	limit := 10
	offset := 0
	if raw := c.Query("limit"); raw != "" {
		parsed, err := strconv.Atoi(raw)
		if err != nil || parsed < 1 || parsed > 100 {
			WriteValidation(c, "limit must be between 1 and 100")
			return 0, 0, false
		}
		limit = parsed
	}
	if raw := c.Query("offset"); raw != "" {
		parsed, err := strconv.Atoi(raw)
		if err != nil || parsed < 0 {
			WriteValidation(c, "offset must be at least 0")
			return 0, 0, false
		}
		offset = parsed
	}
	return limit, offset, true
}
