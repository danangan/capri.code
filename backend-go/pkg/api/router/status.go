package router

import (
	"net/http"

	"github.com/danangan/capri/backend-go/pkg/chats"
	"github.com/danangan/capri/backend-go/pkg/tasks"
)

type statusResponse struct {
	Running bool `json:"running"`
}

// CreateStatusRouter reports whether work is in progress.
func CreateStatusRouter(chatService *chats.ChatService, taskService *tasks.TaskService) *Router {
	r := New()
	r.Handle(http.MethodGet, "/status", func(w http.ResponseWriter, request *http.Request, params Params) {
		running := false
		if chatService != nil && chatService.HasActiveReply() {
			running = true
		}
		if !running && taskService != nil {
			if active, err := taskService.HasActiveRun(); err == nil && active {
				running = true
			}
		}
		WriteJSON(w, http.StatusOK, statusResponse{Running: running})
	})
	return r
}
