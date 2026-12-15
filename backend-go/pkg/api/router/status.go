package router

import (
	"net/http"

	"github.com/danangan/capri/backend-go/pkg/chats"
	"github.com/danangan/capri/backend-go/pkg/tasks"
	"github.com/gin-gonic/gin"
)

type statusResponse struct {
	Running bool `json:"running"`
}

// AddStatusRoutes reports whether work is in progress.
func AddStatusRoutes(r gin.IRoutes, chatService *chats.ChatService, taskService *tasks.TaskService) {
	r.GET("/status", func(c *gin.Context) {
		running := false
		if chatService != nil && chatService.HasActiveReply() {
			running = true
		}
		if !running && taskService != nil {
			if active, err := taskService.HasActiveRun(); err == nil && active {
				running = true
			}
		}
		WriteJSON(c, http.StatusOK, statusResponse{Running: running})
	})
}
