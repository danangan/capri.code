package settings

import (
	"encoding/json"
	"log/slog"
	"regexp"
	"strings"
)

const providersSection = "llm_providers"

// ModelSeparator joins a provider's name and its upstream model id, as in
// "anthropic/claude-opus". Only the first one splits them, since upstream ids can have
// their own.
const ModelSeparator = "/"

var providerNamePattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$`)

// LLMProvider is an OpenAI-compatible server. Its name prefixes its models' ids.
type LLMProvider struct {
	Name   string `json:"name"`
	APIURL string `json:"api_url"`
	APIKey string `json:"api_key"`
}

type LLMProviderUpdate struct {
	APIURL string  `json:"api_url"`
	APIKey *string `json:"api_key"`
}

// ValidProviderName reports whether the name can prefix model ids.
func ValidProviderName(name string) bool {
	return providerNamePattern.MatchString(name)
}

// ValidAPIURL reports whether the URL is an http or https URL.
func ValidAPIURL(url string) bool {
	return apiURLPattern.MatchString(url)
}

// SplitModel splits "provider/model" into the provider's name and the upstream id.
func SplitModel(model string) (provider, upstream string, ok bool) {
	provider, upstream, ok = strings.Cut(model, ModelSeparator)
	return provider, upstream, ok && provider != "" && upstream != ""
}

// FindProvider is the provider with the name, ignoring case.
func FindProvider(providers []LLMProvider, name string) (LLMProvider, bool) {
	for _, provider := range providers {
		if strings.EqualFold(provider.Name, name) {
			return provider, true
		}
	}
	return LLMProvider{}, false
}

// GetProviders has every provider whose key can be decrypted.
func (s *UserConfigStore) GetProviders() []LLMProvider {
	return s.decodeProviders(s.readRaw()[providersSection])
}

func (s *UserConfigStore) SaveProviders(providers []LLMProvider) error {
	stored := make([]json.RawMessage, 0, len(providers))
	for _, provider := range providers {
		value, err := s.encode(provider, "api_key", provider.APIKey)
		if err != nil {
			return err
		}
		stored = append(stored, value)
	}
	value, err := json.Marshal(stored)
	if err != nil {
		return err
	}
	return s.saveSection(providersSection, value)
}

// decodeProviders leaves out a provider that can't be decrypted or is no longer valid,
// so it can be entered again.
func (s *UserConfigStore) decodeProviders(value json.RawMessage) []LLMProvider {
	providers := []LLMProvider{}
	if value == nil {
		return providers
	}
	var stored []LLMProvider
	if err := json.Unmarshal(value, &stored); err != nil {
		slog.Warn("Dropped invalid LLM providers, enter them again")
		return providers
	}
	for _, provider := range stored {
		key, err := s.cipher.Decrypt(provider.APIKey)
		if err != nil || key == "" {
			slog.Warn("Could not decrypt an LLM provider's key, enter it again in Settings", "provider", provider.Name)
			continue
		}
		provider.APIKey = key
		if !ValidProviderName(provider.Name) || !ValidAPIURL(provider.APIURL) {
			slog.Warn("Dropped an invalid LLM provider, enter it again", "provider", provider.Name)
			continue
		}
		providers = append(providers, provider)
	}
	return providers
}
