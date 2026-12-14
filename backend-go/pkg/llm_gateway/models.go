package llm_gateway

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"strings"
	"sync"
	"time"

	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/settings"
)

const listTimeout = 10 * time.Second

// Servers load and unload models, which changes the windows they report.
const windowCacheTTL = 60 * time.Second

// listModels has every provider's models, as "provider/model", in the providers' order.
// A provider that can't be listed is in Errors, so the others still can be used.
func (g *Gateway) listModels(ctx context.Context) llm.GatewayModels {
	providers := g.GetProviders()
	models := make([][]llm.GatewayModel, len(providers))
	errs := make([]error, len(providers))
	var wait sync.WaitGroup
	for i, provider := range providers {
		wait.Add(1)
		go func() {
			defer wait.Done()
			models[i], errs[i] = g.listProvider(ctx, provider)
		}()
	}
	wait.Wait()

	result := llm.GatewayModels{Object: "list", Data: []llm.GatewayModel{}, Errors: []llm.ProviderError{}}
	for i, provider := range providers {
		if errs[i] != nil {
			result.Errors = append(result.Errors, llm.ProviderError{Provider: provider.Name, Message: errs[i].Error()})
			continue
		}
		result.Data = append(result.Data, models[i]...)
	}
	return result
}

func (g *Gateway) listProvider(ctx context.Context, provider settings.LLMProvider) ([]llm.GatewayModel, error) {
	flavor := flavorOf(provider)
	windows := map[string]int{}
	detected := make(chan struct{})
	go func() {
		defer close(detected)
		if flavor.probeWindows {
			windows = g.windows.get(provider)
		}
	}()

	ctx, cancel := context.WithTimeout(ctx, listTimeout)
	defer cancel()
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, strings.TrimRight(provider.APIURL, "/")+"/models"+flavor.modelsQuery, nil)
	if err != nil {
		return nil, err
	}
	flavor.authorize(request.Header, provider.APIKey)
	response, err := http.DefaultClient.Do(request)
	if err != nil {
		return nil, err
	}
	defer response.Body.Close()
	body, err := io.ReadAll(io.LimitReader(response.Body, 10<<20))
	if err != nil {
		return nil, err
	}
	if response.StatusCode >= 400 {
		return nil, fmt.Errorf("HTTP %d: %s", response.StatusCode, truncate(string(body), 300))
	}
	var payload struct {
		Data []struct {
			ID string `json:"id"`
			// vLLM and SGLang
			MaxModelLen int `json:"max_model_len"`
			// OpenRouter and OpenCode
			ContextLength int `json:"context_length"`
			// Anthropic
			MaxInputTokens int `json:"max_input_tokens"`
		} `json:"data"`
	}
	if err := json.Unmarshal(body, &payload); err != nil {
		return nil, fmt.Errorf("unexpected response, check the provider's API URL")
	}

	<-detected
	models := make([]llm.GatewayModel, 0, len(payload.Data))
	for _, entry := range payload.Data {
		if entry.ID == "" {
			continue
		}
		window := firstPositive(entry.MaxModelLen, entry.ContextLength, entry.MaxInputTokens, windows[entry.ID], windows["*"])
		models = append(models, llm.GatewayModel{
			ID: provider.Name + settings.ModelSeparator + entry.ID, Object: "model",
			OwnedBy: provider.Name, ContextLength: window,
		})
	}
	return models, nil
}

// windowCache keeps each provider's detected windows, by its URL.
type windowCache struct {
	lock    sync.Mutex
	entries map[string]windowEntry
}

type windowEntry struct {
	expires time.Time
	windows map[string]int
}

func newWindowCache() *windowCache {
	return &windowCache{entries: map[string]windowEntry{}}
}

func (c *windowCache) get(provider settings.LLMProvider) map[string]int {
	c.lock.Lock()
	entry, ok := c.entries[provider.APIURL]
	c.lock.Unlock()
	if ok && entry.expires.After(time.Now()) {
		return entry.windows
	}
	windows := llm.DetectContextWindows(provider.APIURL, provider.APIKey)
	c.lock.Lock()
	c.entries[provider.APIURL] = windowEntry{expires: time.Now().Add(windowCacheTTL), windows: windows}
	c.lock.Unlock()
	return windows
}

func firstPositive(values ...int) int {
	for _, value := range values {
		if value > 0 {
			return value
		}
	}
	return 0
}

func truncate(text string, max int) string {
	if len(text) <= max {
		return text
	}
	return text[:max]
}
