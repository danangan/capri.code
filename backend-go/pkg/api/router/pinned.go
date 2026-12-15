package router

import (
	"net/http"
	"time"

	"github.com/danangan/capri/backend-go/pkg/chats"
	"github.com/danangan/capri/backend-go/pkg/db"
	"github.com/danangan/capri/backend-go/pkg/tasks"
	"github.com/gin-gonic/gin"
)

type pinnedOrderItem struct {
	Kind string `json:"kind"`
	ID   string `json:"id"`
}

type pinnedOrderBody struct {
	Items []pinnedOrderItem `json:"items"`
}

// AddPinnedRoutes reorders the shared pinned-items section.
func AddPinnedRoutes(r gin.IRoutes, chatStore *chats.ChatStore, taskStore *tasks.TaskStore) {
	r.PUT("/pinned/order", func(c *gin.Context) {
		var body pinnedOrderBody
		if !DecodeJSON(c, &body) {
			return
		}
		if len(body.Items) == 0 {
			WriteValidation(c, "items must not be empty")
			return
		}
		base := time.Now().UTC()
		for i, item := range body.Items {
			when := db.ToText(base.Add(time.Duration(i) * time.Second))
			switch item.Kind {
			case "chat":
				if err := chatStore.SetPinnedAt(item.ID, when); err != nil {
					WriteInternalError(c, err)
					return
				}
			case "task":
				if err := taskStore.SetPinnedAt(item.ID, when); err != nil {
					WriteInternalError(c, err)
					return
				}
			default:
				WriteValidation(c, "kind must be chat or task")
				return
			}
		}
		c.Status(http.StatusNoContent)
	})
}
