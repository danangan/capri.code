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
		{Name: "anthropic", APIURL: "https://api.anthropic.com/v1", APIKey: "a-key"},
		{Name: "opencode", APIURL: "https://opencode.ai/zen/v1", APIKey: "o-key"},
	} {
		if err := service.AddProvider(provider); err != nil {
			t.Fatal(err)
		}
	}
	if err := service.AddProvider(LLMProvider{Name: "Anthropic", APIURL: "https://x.test/v1", APIKey: "k"}); err == nil {
		t.Fatal("a second provider took a name that differs only in case")
	}
	for _, name := range []string{"has/slash", "has space", "", "-dash"} {
		if err := service.AddProvider(LLMProvider{Name: name, APIURL: "https://x.test/v1", APIKey: "k"}); err == nil {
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
	if err := service.UpdateProvider("opencode", LLMProviderUpdate{APIURL: "https://opencode.ai/zen/v1"}); err != nil {
		t.Fatal(err)
	}
	if err := service.DeleteProvider("anthropic"); err != nil {
		t.Fatal(err)
	}
	providers := store.GetProviders()
	if len(providers) != 1 || providers[0].Name != "opencode" || providers[0].APIKey != "o-key" {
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
