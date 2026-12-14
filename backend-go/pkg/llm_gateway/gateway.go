// Package llm_gateway is the sidecar between Capri's agents and the LLM providers. It
// takes OpenAI-compatible requests for "provider/model", sends them to that provider with
// the upstream model id and the provider's key, and lists every provider's models. The
// API and worker never see a provider's key.
package llm_gateway

import (
	"crypto/hmac"
	"encoding/json"
	"net/http"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/settings"
)

type Gateway struct {
	Token        string
	GetProviders func() []settings.LLMProvider
	windows      *windowCache
}

func New(token string, getProviders func() []settings.LLMProvider) *Gateway {
	return &Gateway{Token: token, GetProviders: getProviders, windows: newWindowCache()}
}

func (g *Gateway) ServeHTTP(w http.ResponseWriter, request *http.Request) {
	sent := strings.TrimSpace(strings.TrimPrefix(request.Header.Get("Authorization"), "Bearer "))
	if !hmac.Equal([]byte(sent), []byte(g.Token)) {
		writeError(w, http.StatusUnauthorized, "missing or wrong LLM gateway token")
		return
	}
	switch {
	case request.URL.Path == "/healthz":
		w.WriteHeader(http.StatusNoContent)
	case request.Method == http.MethodGet && request.URL.Path == "/v1/models":
		writeJSON(w, http.StatusOK, g.listModels(request.Context()))
	case strings.HasPrefix(request.URL.Path, "/v1/"):
		g.proxy(w, request)
	default:
		writeError(w, http.StatusNotFound, "not found")
	}
}

func writeJSON(w http.ResponseWriter, status int, value any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(value)
}

// writeError is in OpenAI's shape, so clients show the message.
func writeError(w http.ResponseWriter, status int, message string) {
	writeJSON(w, status, map[string]any{"error": map[string]any{"message": message, "type": "llm_gateway"}})
}
