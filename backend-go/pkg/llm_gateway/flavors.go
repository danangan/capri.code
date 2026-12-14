package llm_gateway

import (
	"net/http"

	"github.com/danangan/capri/backend-go/pkg/settings"
)

// AnthropicVersion is the Claude API version the gateway asks for.
const AnthropicVersion = "2023-06-01"

// userAgent names Capri to providers that ask clients to identify themselves.
const userAgent = "capri"

// flavor is what differs between provider types: their headers, and how to list every
// model. Each is reached through its OpenAI-compatible API, so bodies pass through as is.
type flavor struct {
	// authorize sets the provider's key, and any header every request needs
	authorize func(header http.Header, key string)
	// session passes on the chat or run id, for providers that route or cache by it
	session func(header http.Header, id string)
	// modelsQuery is added to /models, such as to get every page
	modelsQuery string
	// probeWindows also asks the server's own APIs for context windows, as local
	// servers have them
	probeWindows bool
}

var flavors = map[string]flavor{
	settings.ProviderOpenAI: {
		authorize:    bearer,
		probeWindows: true,
	},
	// https://platform.claude.com/docs/en/api/openai-sdk
	settings.ProviderAnthropic: {
		authorize: func(header http.Header, key string) {
			header.Del("Authorization")
			header.Set("x-api-key", key)
			header.Set("anthropic-version", AnthropicVersion)
		},
		// The list has 20 models a page unless told otherwise
		modelsQuery: "?limit=1000",
	},
	// https://opencode.ai/docs/go
	settings.ProviderOpenCodeGo: {
		authorize: func(header http.Header, key string) {
			bearer(header, key)
			header.Set("User-Agent", userAgent)
		},
		session: func(header http.Header, id string) {
			header.Set("x-opencode-session", id)
		},
	},
}

func flavorOf(provider settings.LLMProvider) flavor {
	if flavor, ok := flavors[provider.Type]; ok {
		return flavor
	}
	return flavors[settings.ProviderOpenAI]
}

func bearer(header http.Header, key string) {
	header.Set("Authorization", "Bearer "+key)
}
