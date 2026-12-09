// Package core mirrors capri/core's top-level modules, llm.py and context_window.py.
package core

import (
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"strings"
	"time"

	"github.com/danangrahma/capri-backend-go/internal/capri/core/settings"
)

const LLMTimeoutSeconds = 10

type LLMUnavailableError struct{ Message string }

func (e *LLMUnavailableError) Error() string { return e.Message }

type LLMNotConfiguredError struct{ LLMUnavailableError }

// PickDefaultModel is the preferred model if the LLM server lists it, otherwise the
// first one. Empty if it lists none.
func PickDefaultModel(models []string, preferred string) string {
	for _, model := range models {
		if model == preferred {
			return model
		}
	}
	if len(models) > 0 {
		return models[0]
	}
	return ""
}

// LLMClient lists upstream models with an OpenAI-compatible request, so the API URL
// resolves the same way as the Python backend's.
type LLMClient struct {
	GetConfig         func() (settings.LLMConfig, error)
	GetPreferredModel func() string
}

func NewLLMClient(getConfig func() (settings.LLMConfig, error), getPreferred func() string) *LLMClient {
	return &LLMClient{GetConfig: getConfig, GetPreferredModel: getPreferred}
}

func (c *LLMClient) ListModels() ([]string, error) {
	config, err := c.GetConfig()
	if err != nil {
		return nil, &LLMNotConfiguredError{LLMUnavailableError{Message: err.Error()}}
	}
	url := strings.TrimRight(config.APIURL, "/") + "/models"
	request, err := http.NewRequest(http.MethodGet, url, nil)
	if err != nil {
		return nil, &LLMUnavailableError{Message: err.Error()}
	}
	request.Header.Set("Authorization", "Bearer "+config.APIKey)
	client := &http.Client{Timeout: LLMTimeoutSeconds * time.Second}
	response, err := client.Do(request)
	if err != nil {
		return nil, &LLMUnavailableError{Message: err.Error()}
	}
	defer response.Body.Close()
	body, err := io.ReadAll(io.LimitReader(response.Body, 10<<20))
	if err != nil {
		return nil, &LLMUnavailableError{Message: err.Error()}
	}
	if response.StatusCode >= 400 {
		return nil, &LLMUnavailableError{Message: fmt.Sprintf("HTTP %d: %s", response.StatusCode, truncate(string(body), 300))}
	}
	var payload struct {
		Data []struct {
			ID string `json:"id"`
		} `json:"data"`
	}
	if err := json.Unmarshal(body, &payload); err != nil {
		return nil, &LLMUnavailableError{Message: "unexpected response from the LLM server, check the API URL in Settings"}
	}
	models := make([]string, 0, len(payload.Data))
	for _, model := range payload.Data {
		if model.ID != "" {
			models = append(models, model.ID)
		}
	}
	return models, nil
}

func (c *LLMClient) GetPreferredModelID() string {
	if c.GetPreferredModel == nil {
		return ""
	}
	return c.GetPreferredModel()
}

// GetDefaultModel returns the default, which only exists once the LLM server answers.
func (c *LLMClient) GetDefaultModel() (string, error) {
	models, err := c.ListModels()
	if err != nil {
		return "", err
	}
	model := PickDefaultModel(models, c.GetPreferredModelID())
	if model == "" {
		return "", &LLMUnavailableError{Message: "the LLM server doesn't list any models"}
	}
	return model, nil
}

func truncate(text string, max int) string {
	if len(text) <= max {
		return text
	}
	return text[:max]
}

var _ = errors.New
