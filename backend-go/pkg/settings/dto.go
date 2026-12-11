// Package settings stores the user's application settings.
package settings

import "time"

// How many task runs the worker does at once. Runs beyond it wait for one to end.
const (
	DefaultMaxConcurrentRuns = 1
	MinMaxConcurrentRuns     = 1
	MaxMaxConcurrentRuns     = 10
)

type LLMConfig struct {
	APIURL string `json:"api_url"`
	APIKey string `json:"api_key"`
}

type LLMConfigUpdate struct {
	APIURL string  `json:"api_url"`
	APIKey *string `json:"api_key"`
}

type GitHubConfig struct {
	APIToken string `json:"api_token"`
	// SignatureIDs puts the task, run or chat id lines in a pull request signature. It is
	// unset until the user turns it off in Settings, which means on.
	SignatureIDs *bool `json:"signature_ids"`
}

type GitHubConfigUpdate struct {
	APIToken     *string `json:"api_token"`
	SignatureIDs *bool   `json:"signature_ids"`
}

type SandboxConfig struct {
	Enabled bool `json:"enabled"`
}

type UpdaterConfig struct {
	Enabled       bool       `json:"enabled"`
	LastCheckedAt *time.Time `json:"last_checked_at"`
}

type QuitWarningConfig struct {
	Disabled bool `json:"disabled"`
}

type AgentConfig struct {
	DefaultModel   *string        `json:"default_model"`
	ContextWindows map[string]int `json:"context_windows"`
}

// WorkerConfig is how many task runs happen at once.
type WorkerConfig struct {
	MaxConcurrentRuns int `json:"max_concurrent_runs"`
}

type UserConfig struct {
	LLM         *LLMConfig        `json:"llm"`
	GitHub      *GitHubConfig     `json:"github"`
	Sandbox     SandboxConfig     `json:"sandbox"`
	Agent       AgentConfig       `json:"agent"`
	Worker      WorkerConfig      `json:"worker"`
	Updater     UpdaterConfig     `json:"updater"`
	QuitWarning QuitWarningConfig `json:"quit_warning"`
}

func DefaultUserConfig() UserConfig {
	return UserConfig{
		Sandbox: SandboxConfig{Enabled: true},
		Agent:   AgentConfig{ContextWindows: map[string]int{}},
		Worker:  WorkerConfig{MaxConcurrentRuns: DefaultMaxConcurrentRuns},
		Updater: UpdaterConfig{Enabled: true},
	}
}

// ValidMaxConcurrentRuns reports whether the worker can do that many runs at once.
func ValidMaxConcurrentRuns(runs int) bool {
	return runs >= MinMaxConcurrentRuns && runs <= MaxMaxConcurrentRuns
}
