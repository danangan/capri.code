package settings

import (
	"strings"
	"time"
)

// SettingsError means the change is incomplete. The message says what's missing.
type SettingsError struct{ Message string }

func (e *SettingsError) Error() string { return e.Message }

type NotFoundError struct{ Message string }

func (e *NotFoundError) Error() string { return e.Message }

// SettingsService reads and saves the user's settings.
type SettingsService struct {
	UserConfigStore *UserConfigStore
}

func NewSettingsService(store *UserConfigStore) *SettingsService {
	return &SettingsService{UserConfigStore: store}
}

func (s *SettingsService) GetConfig() UserConfig {
	return s.UserConfigStore.Get()
}

// UpdateGitHub saves the parts the update has and keeps the rest, so the signature setting
// and the token, which share a card, do not clear each other.
func (s *SettingsService) UpdateGitHub(update GitHubConfigUpdate) error {
	var github GitHubConfig
	if saved := s.UserConfigStore.Get().GitHub; saved != nil {
		github = *saved
	}
	if update.APIToken != nil {
		github.APIToken = *update.APIToken
	}
	if update.SignatureIDs != nil {
		github.SignatureIDs = update.SignatureIDs
	}
	if github.APIToken == "" {
		return &SettingsError{Message: "Enter the API token"}
	}
	return s.UserConfigStore.SaveGitHub(github)
}

func (s *SettingsService) UpdateSandbox(sandbox SandboxConfig) error {
	return s.UserConfigStore.SaveSandbox(sandbox)
}

func (s *SettingsService) UpdateWorker(worker WorkerConfig) error {
	if !ValidMaxConcurrentRuns(worker.MaxConcurrentRuns) {
		return &SettingsError{Message: "max_concurrent_runs must be a whole number from 1 to 10"}
	}
	return s.UserConfigStore.SaveWorker(worker)
}

func (s *SettingsService) UpdateUpdater(updater UpdaterConfig) error {
	updater.LastCheckedAt = nil
	return s.UserConfigStore.SaveUpdater(updater)
}

func (s *SettingsService) CheckUpdater() (bool, error) {
	return s.UserConfigStore.ClaimUpdaterCheck(time.Now())
}

func (s *SettingsService) UpdateQuitWarning(qw QuitWarningConfig) error {
	return s.UserConfigStore.SaveQuitWarning(qw)
}

func (s *SettingsService) UpdateAgent(agent AgentConfig) error {
	return s.UserConfigStore.SaveAgent(agent)
}

func (s *SettingsService) AddProvider(provider LLMProvider) error {
	if !ValidProviderName(provider.Name) {
		return &SettingsError{Message: "The label can have letters, digits, '.', '_' and '-', up to 40"}
	}
	if !ValidProviderType(provider.Type) {
		return &SettingsError{Message: "The type must be openai, anthropic or opencode-go"}
	}
	if !ValidAPIURL(provider.APIURL) {
		return &SettingsError{Message: "The API URL must be an http or https URL"}
	}
	if provider.APIKey == "" {
		return &SettingsError{Message: "Enter the API key"}
	}
	providers := s.UserConfigStore.GetProviders()
	if _, exists := FindProvider(providers, provider.Name); exists {
		return &SettingsError{Message: "A provider already has that label"}
	}
	return s.UserConfigStore.SaveProviders(append(providers, provider))
}

// UpdateProvider keeps the saved key when the update has none and the URL is the same.
// A new type keeps it too: the key still goes to the same server, in that type's header.
func (s *SettingsService) UpdateProvider(name string, update LLMProviderUpdate) error {
	if update.Type != "" && !ValidProviderType(update.Type) {
		return &SettingsError{Message: "The type must be openai, anthropic or opencode-go"}
	}
	if !ValidAPIURL(update.APIURL) {
		return &SettingsError{Message: "The API URL must be an http or https URL"}
	}
	providers := s.UserConfigStore.GetProviders()
	for i, provider := range providers {
		if !strings.EqualFold(provider.Name, name) {
			continue
		}
		if update.APIKey != nil {
			provider.APIKey = *update.APIKey
		} else if provider.APIURL != update.APIURL {
			// Reusing the key for a new URL would let anyone who can reach the API send
			// the key to their own server
			return &SettingsError{Message: "Enter the API key, which is required for a new URL"}
		}
		provider.APIURL = update.APIURL
		if update.Type != "" {
			provider.Type = update.Type
		}
		providers[i] = provider
		return s.UserConfigStore.SaveProviders(providers)
	}
	return &NotFoundError{Message: "No provider has that label"}
}

func (s *SettingsService) DeleteProvider(name string) error {
	providers := s.UserConfigStore.GetProviders()
	kept := make([]LLMProvider, 0, len(providers))
	for _, provider := range providers {
		if !strings.EqualFold(provider.Name, name) {
			kept = append(kept, provider)
		}
	}
	if len(kept) == len(providers) {
		return &NotFoundError{Message: "No provider has that label"}
	}
	return s.UserConfigStore.SaveProviders(kept)
}
