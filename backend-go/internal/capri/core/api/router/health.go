package router

import (
	"net/http"

	"github.com/danangrahma/capri-backend-go/internal/capri/version"
)

// CreateHealthRouter only says that it's running, so it doesn't need the token.
func CreateHealthRouter() *Router {
	r := New()
	r.Handle(http.MethodGet, "/healthz", func(w http.ResponseWriter, request *http.Request, params Params) {
		var value any
		if version.Get() != "" {
			value = version.Get()
		}
		WriteJSON(w, http.StatusOK, map[string]any{"status": "success", "version": value})
	})
	return r
}
