package router

import (
	"net/http"

	"github.com/danangan/capri/backend-go/pkg/chats"
	"github.com/danangan/capri/backend-go/pkg/tasks"
)

type runningStatus struct {
	Running bool `json:"running"`
}

// CreateStatusRouter reports whether work is running now.
func CreateStatusRouter(taskService *tasks.TaskService, chatService *chats.ChatService) *Router {
	r := New()
	r.Handle(http.MethodGet, "/status/running", func(w http.ResponseWriter, request *http.Request, params Params) {
		running, err := taskService.HasRunningWork()
		if err != nil {
			WriteError(w, http.StatusInternalServerError, err.Error())
			return
		}
		if !running {
			running = chatService.HasActiveReply()
		}
		WriteJSON(w, http.StatusOK, runningStatus{Running: running})
	})
	return r
}
