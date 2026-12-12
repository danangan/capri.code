package router

import (
	"encoding/json"
	"fmt"
	"net/http"
	"strconv"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/chats"
	"github.com/danangan/capri/backend-go/pkg/tasks"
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

func validateRepos(w http.ResponseWriter, repos []string) bool {
	for _, repo := range repos {
		if !tasks.ValidRepo(repo) {
			WriteValidation(w, "repo must be owner/name")
			return false
		}
	}
	return true
}

// CreateChatRouter serves /chats. Replies stream as OpenAI
// chat.completion.chunk server-sent events, see ChatService.Reply.
func CreateChatRouter(service *chats.ChatService) *Router {
	r := New()
	r.Handle(http.MethodPost, "/chats", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body chatRequest
		if !DecodeJSON(w, request, &body) {
			return
		}
		message, ok := trimMessage(body.Message)
		if !ok {
			WriteValidation(w, "message must not be empty")
			return
		}
		repos := body.Repos
		if len(repos) == 0 && body.Repo != nil {
			repos = []string{*body.Repo}
		}
		if !validateRepos(w, repos) {
			return
		}
		if strings.TrimSpace(body.Model) == "" {
			WriteValidation(w, "model must not be empty")
			return
		}
		baseBranch := strings.TrimSpace(body.BaseBranch)
		if baseBranch == "" {
			baseBranch = "main"
		}
		events, err := service.CreateChat(request.Context(), chats.NewChat{
			ChatRepos: chats.ChatRepos{Repos: repos, BaseBranch: baseBranch},
			Message:   message, Model: strings.TrimSpace(body.Model),
		})
		if err != nil {
			writeChatError(w, request, err)
			return
		}
		streamChatEvents(w, events)
	})

	r.Handle(http.MethodGet, "/chats", func(w http.ResponseWriter, request *http.Request, params Params) {
		limit, offset, ok := pagination(w, request)
		if !ok {
			return
		}
		search := request.URL.Query().Get("search")
		if len(search) > 200 {
			WriteValidation(w, "search must be at most 200 characters")
			return
		}
		var hasRepo *bool
		if raw := request.URL.Query().Get("has_repo"); raw != "" {
			value, err := strconv.ParseBool(raw)
			if err != nil {
				WriteValidation(w, "has_repo must be a boolean")
				return
			}
			hasRepo = &value
		}
		var pinned *bool
		if raw := request.URL.Query().Get("pinned"); raw != "" {
			value, err := strconv.ParseBool(raw)
			if err != nil {
				WriteValidation(w, "pinned must be a boolean")
				return
			}
			pinned = &value
		}
		page, err := service.ListChats(request.Context(), limit, offset, strings.TrimSpace(search), hasRepo, pinned)
		if err != nil {
			WriteInternalError(w, request, err)
			return
		}
		WriteJSON(w, http.StatusOK, page)
	})

	r.Handle(http.MethodGet, "/chats/{chat_id}", func(w http.ResponseWriter, request *http.Request, params Params) {
		chat, err := service.GetChat(request.Context(), params["chat_id"])
		if err != nil {
			WriteInternalError(w, request, err)
			return
		}
		if chat == nil {
			WriteError(w, http.StatusNotFound, "Chat not found")
			return
		}
		WriteJSON(w, http.StatusOK, chat)
	})

	r.Handle(http.MethodPatch, "/chats/{chat_id}/model", func(w http.ResponseWriter, request *http.Request, params Params) {
		model := strings.TrimSpace(request.URL.Query().Get("model"))
		if model == "" {
			WriteValidation(w, "model must not be empty")
			return
		}
		chat, err := service.UpdateModel(request.Context(), params["chat_id"], model)
		if err != nil {
			WriteInternalError(w, request, err)
			return
		}
		if chat == nil {
			WriteError(w, http.StatusNotFound, "Chat not found")
			return
		}
		WriteJSON(w, http.StatusOK, chat)
	})

	r.Handle(http.MethodPatch, "/chats/{chat_id}/repos", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body chatReposRequest
		if !DecodeJSON(w, request, &body) {
			return
		}
		if !validateRepos(w, body.Repos) {
			return
		}
		baseBranch := strings.TrimSpace(body.BaseBranch)
		if baseBranch == "" {
			baseBranch = "main"
		}
		chat, err := service.UpdateRepos(request.Context(), params["chat_id"], chats.ChatRepos{Repos: body.Repos, BaseBranch: baseBranch})
		if err != nil {
			WriteInternalError(w, request, err)
			return
		}
		if chat == nil {
			WriteError(w, http.StatusNotFound, "Chat not found")
			return
		}
		WriteJSON(w, http.StatusOK, chat)
	})

	r.Handle(http.MethodPost, "/chats/{chat_id}/pin", func(w http.ResponseWriter, request *http.Request, params Params) {
		chat, err := service.SetPinned(request.Context(), params["chat_id"], true)
		writeChatResult(w, request, chat, err)
	})

	r.Handle(http.MethodPost, "/chats/{chat_id}/unpin", func(w http.ResponseWriter, request *http.Request, params Params) {
		chat, err := service.SetPinned(request.Context(), params["chat_id"], false)
		writeChatResult(w, request, chat, err)
	})

	r.Handle(http.MethodPatch, "/chats/{chat_id}/title", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body chatTitleRequest
		if !DecodeJSON(w, request, &body) {
			return
		}
		title, ok := trimMessage(body.Title)
		if !ok || len(title) > chats.MaxTitleChars {
			WriteValidation(w, fmt.Sprintf("title must be between 1 and %d characters", chats.MaxTitleChars))
			return
		}
		chat, err := service.RenameChat(request.Context(), params["chat_id"], title)
		if err != nil {
			WriteInternalError(w, request, err)
			return
		}
		if chat == nil {
			WriteError(w, http.StatusNotFound, "Chat not found")
			return
		}
		WriteJSON(w, http.StatusOK, chat)
	})

	r.Handle(http.MethodPost, "/chats/{chat_id}/messages", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body chatMessageRequest
		if !DecodeJSON(w, request, &body) {
			return
		}
		message, ok := trimMessage(body.Message)
		if !ok {
			WriteValidation(w, "message must not be empty")
			return
		}
		events, err := service.Reply(request.Context(), params["chat_id"], message)
		if err != nil {
			writeChatError(w, request, err)
			return
		}
		streamChatEvents(w, events)
	})

	r.Handle(http.MethodPost, "/chats/{chat_id}/confirmations/{confirmation_id}", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body confirmationRequest
		if !DecodeJSON(w, request, &body) {
			return
		}
		if !service.Confirm(params["chat_id"], params["confirmation_id"], body.Confirmed) {
			WriteError(w, http.StatusNotFound, "Confirmation not found")
			return
		}
		w.WriteHeader(http.StatusNoContent)
	})

	r.Handle(http.MethodPost, "/chats/bulk-delete", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body bulkDeleteChatRequest
		if !DecodeJSON(w, request, &body) {
			return
		}
		if len(body.IDs) < 1 || len(body.IDs) > 100 {
			WriteValidation(w, "ids must have between 1 and 100 items")
			return
		}
		seen := map[string]bool{}
		for _, chatID := range body.IDs {
			if seen[chatID] {
				continue
			}
			seen[chatID] = true
			if _, err := service.DeleteChat(chatID); err != nil {
				WriteInternalError(w, request, err)
				return
			}
		}
		WriteJSON(w, http.StatusOK, bulkDeleteChatResult{Kept: []string{}})
	})

	r.Handle(http.MethodDelete, "/chats/{chat_id}", func(w http.ResponseWriter, request *http.Request, params Params) {
		deleted, err := service.DeleteChat(params["chat_id"])
		if err != nil {
			WriteInternalError(w, request, err)
			return
		}
		if !deleted {
			WriteError(w, http.StatusNotFound, "Chat not found")
			return
		}
		w.WriteHeader(http.StatusNoContent)
	})
	return r
}

func writeChatResult(w http.ResponseWriter, request *http.Request, chat *chats.Chat, err error) {
	if err != nil {
		WriteInternalError(w, request, err)
		return
	}
	if chat == nil {
		WriteError(w, http.StatusNotFound, "Chat not found")
		return
	}
	WriteJSON(w, http.StatusOK, chat)
}

func writeChatError(w http.ResponseWriter, request *http.Request, err error) {
	switch err.(type) {
	case *chats.ChatBusyError:
		WriteError(w, http.StatusConflict, "Wait for the current reply to finish")
	case *chats.ChatNotFoundError:
		WriteError(w, http.StatusNotFound, "Chat not found")
	default:
		WriteInternalError(w, request, err)
	}
}

func streamChatEvents(w http.ResponseWriter, events <-chan map[string]any) {
	w.Header().Set("Content-Type", "text/event-stream")
	w.Header().Set("Cache-Control", "no-cache")
	w.WriteHeader(http.StatusOK)
	flusher, _ := w.(http.Flusher)
	for event := range events {
		data, err := json.Marshal(event)
		if err != nil {
			continue
		}
		fmt.Fprintf(w, "data: %s\n\n", data)
		if flusher != nil {
			flusher.Flush()
		}
	}
	fmt.Fprint(w, "data: [DONE]\n\n")
	if flusher != nil {
		flusher.Flush()
	}
}

func pagination(w http.ResponseWriter, request *http.Request) (int, int, bool) {
	query := request.URL.Query()
	limit := 10
	offset := 0
	if raw := query.Get("limit"); raw != "" {
		parsed, err := strconv.Atoi(raw)
		if err != nil || parsed < 1 || parsed > 100 {
			WriteValidation(w, "limit must be between 1 and 100")
			return 0, 0, false
		}
		limit = parsed
	}
	if raw := query.Get("offset"); raw != "" {
		parsed, err := strconv.Atoi(raw)
		if err != nil || parsed < 0 {
			WriteValidation(w, "offset must be at least 0")
			return 0, 0, false
		}
		offset = parsed
	}
	return limit, offset, true
}
