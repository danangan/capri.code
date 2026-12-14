package router

import (
	"net/http"
	"time"

	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/version"
)

// CreateHealthRouter only says what's running, so it doesn't need the token. The UI
// waits for llm_gateway too, as the gateway can start after the API.
func CreateHealthRouter(getEndpoint func() (llm.Endpoint, error)) *Router {
	r := New()
	r.Handle(http.MethodGet, "/healthz", func(w http.ResponseWriter, request *http.Request, params Params) {
		var value any
		if version.Get() != "" {
			value = version.Get()
		}
		endpoint, err := getEndpoint()
		gateway := err == nil && llm.GatewayReady(endpoint, time.Second)
		WriteJSON(w, http.StatusOK, map[string]any{"status": "success", "version": value, "llm_gateway": gateway})
	})
	return r
}
