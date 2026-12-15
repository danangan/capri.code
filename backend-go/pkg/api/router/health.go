package router

import (
	"net/http"
	"time"

	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/version"
	"github.com/gin-gonic/gin"
)

// AddHealthRoutes only says what's running, so it doesn't need the token. The UI
// waits for llm_gateway too, as the gateway can start after the API.
func AddHealthRoutes(r gin.IRoutes, getEndpoint func() (llm.Endpoint, error)) {
	r.GET("/healthz", func(c *gin.Context) {
		var value any
		if version.Get() != "" {
			value = version.Get()
		}
		endpoint, err := getEndpoint()
		gateway := err == nil && llm.GatewayReady(endpoint, time.Second)
		WriteJSON(c, http.StatusOK, map[string]any{"status": "success", "version": value, "llm_gateway": gateway})
	})
}
