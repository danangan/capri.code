package llm

import (
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"time"
)

// Endpoint is where the LLM gateway listens and the token it takes. The gateway writes
// it next to the database when it starts, and the API and worker read it.
type Endpoint struct {
	// URL is OpenAI-compatible, such as http://127.0.0.1:1234/v1
	URL   string `json:"url"`
	Token string `json:"token"`
}

// SessionHeader carries the chat or run id to the gateway, which passes it on to providers
// that group requests by session.
const SessionHeader = "X-Capri-Session"

// GatewayNotRunningError means the gateway hasn't written its endpoint yet.
type GatewayNotRunningError struct{ LLMUnavailableError }

// GatewayFile is next to the database, since the gateway reads that database's providers.
func GatewayFile(databasePath string) string {
	return filepath.Join(filepath.Dir(databasePath), "llm-gateway.json")
}

func LoadEndpoint(databasePath string) (Endpoint, error) {
	data, err := os.ReadFile(GatewayFile(databasePath))
	if errors.Is(err, os.ErrNotExist) {
		return Endpoint{}, &GatewayNotRunningError{LLMUnavailableError{Message: "the LLM gateway isn't running"}}
	}
	if err != nil {
		return Endpoint{}, err
	}
	var endpoint Endpoint
	if err := json.Unmarshal(data, &endpoint); err != nil || endpoint.URL == "" || endpoint.Token == "" {
		return Endpoint{}, &GatewayNotRunningError{LLMUnavailableError{Message: "the LLM gateway's endpoint file is invalid"}}
	}
	return endpoint, nil
}

// SaveEndpoint replaces the file in one step, readable only by the user, since it has the
// token.
func SaveEndpoint(databasePath string, endpoint Endpoint) error {
	data, err := json.Marshal(endpoint)
	if err != nil {
		return err
	}
	path := GatewayFile(databasePath)
	temp, err := os.CreateTemp(filepath.Dir(path), ".llm-gateway-*.json")
	if err != nil {
		return err
	}
	defer os.Remove(temp.Name())
	if err := temp.Chmod(0o600); err != nil {
		temp.Close()
		return err
	}
	if _, err := temp.Write(data); err != nil {
		temp.Close()
		return err
	}
	if err := temp.Close(); err != nil {
		return err
	}
	return os.Rename(temp.Name(), path)
}

// GatewayModel is an entry of the gateway's /models. ContextLength is 0 when the
// provider doesn't report it.
type GatewayModel struct {
	ID            string `json:"id"`
	Object        string `json:"object"`
	OwnedBy       string `json:"owned_by"`
	ContextLength int    `json:"context_length,omitempty"`
}

// ProviderError is a provider the gateway couldn't list models from.
type ProviderError struct {
	Provider string `json:"provider"`
	Message  string `json:"message"`
}

type GatewayModels struct {
	Object string          `json:"object"`
	Data   []GatewayModel  `json:"data"`
	Errors []ProviderError `json:"errors"`
}

// IDs are the models' "provider/model" ids, in the gateway's order.
func (m GatewayModels) IDs() []string {
	ids := make([]string, 0, len(m.Data))
	for _, model := range m.Data {
		ids = append(ids, model.ID)
	}
	return ids
}

// GatewayReady is whether the gateway has written its endpoint and answers on it.
func GatewayReady(endpoint Endpoint, timeout time.Duration) bool {
	address, err := url.Parse(endpoint.URL)
	if err != nil {
		return false
	}
	address.Path = "/healthz"
	request, err := http.NewRequest(http.MethodGet, address.String(), nil)
	if err != nil {
		return false
	}
	request.Header.Set("Authorization", "Bearer "+endpoint.Token)
	response, err := (&http.Client{Timeout: timeout}).Do(request)
	if err != nil {
		return false
	}
	response.Body.Close()
	return response.StatusCode < 300
}

// ListGatewayModels asks the gateway for every provider's models.
func ListGatewayModels(endpoint Endpoint, timeout time.Duration) (GatewayModels, error) {
	request, err := http.NewRequest(http.MethodGet, strings.TrimRight(endpoint.URL, "/")+"/models", nil)
	if err != nil {
		return GatewayModels{}, &LLMUnavailableError{Message: err.Error()}
	}
	request.Header.Set("Authorization", "Bearer "+endpoint.Token)
	response, err := (&http.Client{Timeout: timeout}).Do(request)
	if err != nil {
		return GatewayModels{}, &LLMUnavailableError{Message: "could not reach the LLM gateway: " + err.Error()}
	}
	defer response.Body.Close()
	body, err := io.ReadAll(io.LimitReader(response.Body, 10<<20))
	if err != nil {
		return GatewayModels{}, &LLMUnavailableError{Message: err.Error()}
	}
	if response.StatusCode >= 400 {
		return GatewayModels{}, &LLMUnavailableError{Message: fmt.Sprintf("the LLM gateway returned HTTP %d: %s", response.StatusCode, truncate(string(body), 300))}
	}
	var models GatewayModels
	if err := json.Unmarshal(body, &models); err != nil {
		return GatewayModels{}, &LLMUnavailableError{Message: "unexpected response from the LLM gateway"}
	}
	return models, nil
}
