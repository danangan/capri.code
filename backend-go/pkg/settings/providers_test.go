package settings

import (
	"path/filepath"
	"strings"
	"testing"
)

func TestProvidersKeepTheirKeysEncryptedAndApart(t *testing.T) {
	store, err := OpenUserConfigStore(filepath.Join(t.TempDir(), "settings.db"))
	if err != nil {
		t.Fatal(err)
	}
	service := NewSettingsService(store)
	for _, provider := range []LLMProvider{
		{Name: "anthropic", Type: ProviderAnthropic, APIURL: "https://api.anthropic.com/v1", APIKey: "a-key"},
		{Name: "opencode", Type: ProviderOpenCodeGo, APIURL: "https://opencode.ai/inference/go/v1", APIKey: "o-key"},
	} {
		if err := service.AddProvider(provider); err != nil {
			t.Fatal(err)
		}
	}
	if err := service.AddProvider(LLMProvider{Name: "Anthropic", Type: ProviderOpenAI, APIURL: "https://x.test/v1", APIKey: "k"}); err == nil {
		t.Fatal("a second provider took a name that differs only in case")
	}
	for _, name := range []string{"has/slash", "has space", "", "-dash"} {
		if err := service.AddProvider(LLMProvider{Name: name, Type: ProviderOpenAI, APIURL: "https://x.test/v1", APIKey: "k"}); err == nil {
			t.Errorf("added a provider named %q", name)
		}
	}

	raw := string(store.readRaw()[providersSection])
	for _, key := range []string{"a-key", "o-key"} {
		if strings.Contains(raw, key) {
			t.Fatalf("the database has the key %q in plain text", key)
		}
	}

	if err := service.UpdateProvider("opencode", LLMProviderUpdate{APIURL: "https://evil.test/v1"}); err == nil {
		t.Fatal("a new URL kept the saved key")
	}
	if err := service.UpdateProvider("opencode", LLMProviderUpdate{APIURL: "https://opencode.ai/inference/go/v1"}); err != nil {
		t.Fatal(err)
	}
	if err := service.DeleteProvider("anthropic"); err != nil {
		t.Fatal(err)
	}
	providers := store.GetProviders()
	if len(providers) != 1 || providers[0].Name != "opencode" || providers[0].Type != ProviderOpenCodeGo || providers[0].APIKey != "o-key" {
		t.Fatalf("providers = %+v", providers)
	}
}

func TestSplitModelSplitsOnTheFirstSeparator(t *testing.T) {
	provider, upstream, ok := SplitModel("openrouter/anthropic/claude")
	if !ok || provider != "openrouter" || upstream != "anthropic/claude" {
		t.Fatalf("got %q %q %v", provider, upstream, ok)
	}
	for _, model := range []string{"gpt-5", "/gpt-5", "openai/"} {
		if _, _, ok := SplitModel(model); ok {
			t.Errorf("split %q", model)
		}
	}
}

func TestProvidersNeedAKnownType(t *testing.T) {
	store, err := OpenUserConfigStore(filepath.Join(t.TempDir(), "settings.db"))
	if err != nil {
		t.Fatal(err)
	}
	service := NewSettingsService(store)
	for _, providerType := range []string{"", "gemini", "OpenAI"} {
		if err := service.AddProvider(LLMProvider{Name: "p", Type: providerType, APIURL: "https://x.test/v1", APIKey: "k"}); err == nil {
			t.Errorf("added a provider of type %q", providerType)
		}
	}
}

// Providers saved before types existed keep what the gateway did for them: OpenCode by
// its URL, and the rest as OpenAI-compatible.
func TestProvidersWithoutATypeGetOneFromTheirURL(t *testing.T) {
	store, err := OpenUserConfigStore(filepath.Join(t.TempDir(), "settings.db"))
	if err != nil {
		t.Fatal(err)
	}
	if err := store.SaveProviders([]LLMProvider{
		{Name: "oc", APIURL: "https://opencode.ai/zen/v1", APIKey: "k"},
		{Name: "local", APIURL: "http://127.0.0.1:8080/v1", APIKey: "k"},
	}); err != nil {
		t.Fatal(err)
	}
	providers := store.GetProviders()
	if len(providers) != 2 || providers[0].Type != ProviderOpenCodeGo || providers[1].Type != ProviderOpenAI {
		t.Fatalf("providers = %+v", providers)
	}
}

// The key goes to the same server in the new type's header, so it doesn't need entering
// again. A new URL still does.
func TestProviderTypeCanChangeAndKeepsTheKey(t *testing.T) {
	store, err := OpenUserConfigStore(filepath.Join(t.TempDir(), "settings.db"))
	if err != nil {
		t.Fatal(err)
	}
	service := NewSettingsService(store)
	url := "https://llm.example.com/v1"
	if err := service.AddProvider(LLMProvider{Name: "work", Type: ProviderOpenAI, APIURL: url, APIKey: "k"}); err != nil {
		t.Fatal(err)
	}
	if err := service.UpdateProvider("work", LLMProviderUpdate{Type: "gemini", APIURL: url}); err == nil {
		t.Fatal("changed to an unknown type")
	}
	if err := service.UpdateProvider("work", LLMProviderUpdate{Type: ProviderAnthropic, APIURL: url}); err != nil {
		t.Fatal(err)
	}
	if err := service.UpdateProvider("work", LLMProviderUpdate{APIURL: url}); err != nil {
		t.Fatal(err)
	}
	providers := store.GetProviders()
	if len(providers) != 1 || providers[0].Type != ProviderAnthropic || providers[0].APIKey != "k" {
		t.Fatalf("providers = %+v", providers)
	}
	if err := service.UpdateProvider("work", LLMProviderUpdate{Type: ProviderOpenCodeGo, APIURL: "https://opencode.ai/inference/go/v1"}); err == nil {
		t.Fatal("a new URL kept the saved key")
	}
}
