package llm

import (
	"encoding/json"
	"io"
	"log/slog"
	"net/http"
	"strings"
	"sync"
	"time"
)

// Used when neither Settings nor the LLM provider gives a model's window.
const DefaultContextWindow = 200000
const probeTimeoutSeconds = 3

// Servers load and unload models, which changes what they report.
const cacheSeconds = 60

// DetectContextWindows returns the windows an upstream server reports, by its own model
// IDs, with "*" for one that applies to every model.
func DetectContextWindows(apiURL, apiKey string) map[string]int {
	base := strings.TrimRight(apiURL, "/")
	root := strings.TrimSuffix(base, "/v1")
	client := &http.Client{Timeout: probeTimeoutSeconds * time.Second}
	windows := map[string]int{}

	get := func(url string) any {
		request, err := http.NewRequest(http.MethodGet, url, nil)
		if err != nil {
			return nil
		}
		request.Header.Set("Authorization", "Bearer "+apiKey)
		response, err := client.Do(request)
		if err != nil {
			return nil
		}
		defer response.Body.Close()
		if response.StatusCode >= 400 {
			return nil
		}
		body, err := io.ReadAll(io.LimitReader(response.Body, 10<<20))
		if err != nil {
			return nil
		}
		var bodyValue any
		if json.Unmarshal(body, &bodyValue) != nil {
			return nil
		}
		return bodyValue
	}

	// vLLM and SGLang add max_model_len, OpenRouter adds context_length
	for _, entry := range entries(get(base+"/models"), "data") {
		window := positive(entry["max_model_len"])
		if window == 0 {
			window = positive(entry["context_length"])
		}
		addWindow(windows, entry["id"], window)
	}
	// Ollama lists only loaded models, with the window they were loaded with
	for _, entry := range entries(get(root+"/api/ps"), "models") {
		window := positive(entry["context_length"])
		addWindow(windows, entry["name"], window)
		addWindow(windows, entry["model"], window)
	}
	// LM Studio: only loaded ones
	for _, entry := range entries(get(root+"/api/v0/models"), "data") {
		addWindow(windows, entry["id"], positive(entry["loaded_context_length"]))
	}
	// llama.cpp runs one window for the whole server
	if props, ok := get(root + "/props").(map[string]any); ok {
		if generation, ok := props["default_generation_settings"].(map[string]any); ok {
			addWindow(windows, "*", positive(generation["n_ctx"]))
		}
	}
	return windows
}

func entries(body any, key string) []map[string]any {
	object, ok := body.(map[string]any)
	if !ok {
		return nil
	}
	items, ok := object[key].([]any)
	if !ok {
		return nil
	}
	out := make([]map[string]any, 0, len(items))
	for _, item := range items {
		if entry, ok := item.(map[string]any); ok {
			out = append(out, entry)
		}
	}
	return out
}

// addWindow keeps the first server to report a model.
func addWindow(windows map[string]int, model any, window int) {
	name, ok := model.(string)
	if !ok || name == "" || window <= 0 {
		return
	}
	if _, exists := windows[name]; !exists {
		windows[name] = window
	}
}

func positive(value any) int {
	switch typed := value.(type) {
	case float64:
		if typed > 0 {
			return int(typed)
		}
	case int:
		if typed > 0 {
			return typed
		}
	}
	return 0
}

// ContextWindowResolver gives a model's window: the one set in Settings, else the one
// its provider reports through the gateway, else DefaultContextWindow.
type ContextWindowResolver struct {
	GetEndpoint  func() (Endpoint, error)
	GetOverrides func() map[string]int

	lock  sync.Mutex
	cache *windowCache
}

type windowCache struct {
	url     string
	expires time.Time
	windows map[string]int
}

func NewContextWindowResolver(getEndpoint func() (Endpoint, error), getOverrides func() map[string]int) *ContextWindowResolver {
	return &ContextWindowResolver{GetEndpoint: getEndpoint, GetOverrides: getOverrides}
}

// Detected is what the providers report, by "provider/model" id, cached for
// cacheSeconds. Empty if the gateway can't be reached.
func (r *ContextWindowResolver) Detected() map[string]int {
	endpoint, err := r.GetEndpoint()
	if err != nil {
		return map[string]int{}
	}
	r.lock.Lock()
	cache := r.cache
	if cache != nil && cache.url == endpoint.URL && cache.expires.After(time.Now()) {
		defer r.lock.Unlock()
		return cache.windows
	}
	r.lock.Unlock()

	windows := map[string]int{}
	if models, err := ListGatewayModels(endpoint, probeTimeoutSeconds*2*time.Second); err == nil {
		for _, model := range models.Data {
			if model.ContextLength > 0 {
				windows[model.ID] = model.ContextLength
			}
		}
	}
	r.lock.Lock()
	r.cache = &windowCache{url: endpoint.URL, expires: time.Now().Add(cacheSeconds * time.Second), windows: windows}
	r.lock.Unlock()
	return windows
}

func (r *ContextWindowResolver) Get(model string) int {
	if override := r.GetOverrides()[model]; override > 0 {
		return override
	}
	if window := r.Detected()[model]; window > 0 {
		return window
	}
	slog.Warn("The LLM provider doesn't report the model's context window, so the default is used. Set it in Settings if that's wrong.", "model", model, "context_window", DefaultContextWindow)
	return DefaultContextWindow
}
