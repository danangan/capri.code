package router

import (
	"net/http"
	"time"

	"github.com/danangan/capri/backend-go/pkg/chats"
	"github.com/danangan/capri/backend-go/pkg/db"
	"github.com/danangan/capri/backend-go/pkg/tasks"
)

type pinnedOrderItem struct {
	Kind string `json:"kind"`
	ID   string `json:"id"`
}

type pinnedOrderBody struct {
	Items []pinnedOrderItem `json:"items"`
}

// CreatePinnedRouter reorders the shared pinned-items section.
func CreatePinnedRouter(chatStore *chats.ChatStore, taskStore *tasks.TaskStore) *Router {
	r := New()
	r.Handle(http.MethodPut, "/pinned/order", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body pinnedOrderBody
		if !DecodeJSON(w, request, &body) {
			return
		}
		if len(body.Items) == 0 {
			WriteValidation(w, "items must not be empty")
			return
		}
		base := time.Now().UTC()
		for i, item := range body.Items {
			when := db.ToText(base.Add(time.Duration(i) * time.Second))
			switch item.Kind {
			case "chat":
				if err := chatStore.SetPinnedAt(item.ID, when); err != nil {
					WriteError(w, http.StatusInternalServerError, err.Error())
					return
				}
			case "task":
				if err := taskStore.SetPinnedAt(item.ID, when); err != nil {
					WriteError(w, http.StatusInternalServerError, err.Error())
					return
				}
			default:
				WriteValidation(w, "kind must be chat or task")
				return
			}
		}
		w.WriteHeader(http.StatusNoContent)
	})
	return r
}
