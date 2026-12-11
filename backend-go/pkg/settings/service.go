package settings

import "time"

// SettingsError means the change is incomplete. The message says what's missing.
type SettingsError struct{ Message string }

func (e *SettingsError) Error() string { return e.Message }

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

func (s *SettingsService) UpdateLLM(update LLMConfigUpdate) error {
	if update.APIKey != nil {
		return s.UserConfigStore.SaveLLM(LLMConfig{APIURL: update.APIURL, APIKey: *update.APIKey})
	}
	// Reusing the key for a new URL would let anyone who can reach the API send the key
	// to their own server
	saved := s.UserConfigStore.Get().LLM
	if saved == nil || saved.APIURL != update.APIURL {
		return &SettingsError{Message: "Enter the API key, which is required for a new URL"}
	}
	return nil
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
