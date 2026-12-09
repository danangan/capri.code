// Package settings stores the user's LLM, GitHub, sandbox and agent settings.
package settings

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
}

type GitHubConfigUpdate struct {
	APIToken *string `json:"api_token"`
}

type SandboxConfig struct {
	Enabled bool `json:"enabled"`
}

type AgentConfig struct {
	DefaultModel   *string        `json:"default_model"`
	ContextWindows map[string]int `json:"context_windows"`
}

type UserConfig struct {
	LLM     *LLMConfig    `json:"llm"`
	GitHub  *GitHubConfig `json:"github"`
	Sandbox SandboxConfig `json:"sandbox"`
	Agent   AgentConfig   `json:"agent"`
}

func DefaultUserConfig() UserConfig {
	return UserConfig{
		Sandbox: SandboxConfig{Enabled: true},
		Agent:   AgentConfig{ContextWindows: map[string]int{}},
	}
}
