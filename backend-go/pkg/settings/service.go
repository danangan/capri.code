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

func (s *SettingsService) UpdateGitHub(update GitHubConfigUpdate) error {
	token := update.APIToken
	if token == nil {
		if saved := s.UserConfigStore.Get().GitHub; saved != nil {
			token = &saved.APIToken
		}
	}
	if token == nil {
		return &SettingsError{Message: "Enter the API token"}
	}
	return s.UserConfigStore.SaveGitHub(GitHubConfig{APIToken: *token})
}

func (s *SettingsService) UpdateSandbox(sandbox SandboxConfig) error {
	return s.UserConfigStore.SaveSandbox(sandbox)
}

func (s *SettingsService) UpdateWorker(worker WorkerConfig) error {
	if !ValidMaxConcurrentRuns(worker.MaxConcurrentRuns) {
		return &SettingsError{Message: "max_concurrent_runs must be a whole number from 1 to 5"}
	}
	return s.UserConfigStore.SaveWorker(worker)
}

func (s *SettingsService) UpdateUpdater(updater UpdaterConfig) error {
	updater.LastCheckedAt = nil
	return s.UserConfigStore.SaveUpdater(updater)
}

func (s *SettingsService) UpdateQuitWarning(quitWarning QuitWarningConfig) error {
	return s.UserConfigStore.SaveQuitWarning(quitWarning)
}

func (s *SettingsService) CheckUpdater() (bool, error) {
	return s.UserConfigStore.ClaimUpdaterCheck(time.Now())
}

func (s *SettingsService) UpdateAgent(agent AgentConfig) error {
	return s.UserConfigStore.SaveAgent(agent)
}
