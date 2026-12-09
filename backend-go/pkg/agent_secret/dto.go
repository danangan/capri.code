// Package agent_secret stores the secrets the agent's sandbox gets as environment
// variables.
package agent_secret

// NewAgentSecret is a secret to create. Its value is what the sandbox's environment
// gets.
type NewAgentSecret struct {
	Name        string
	Description string
	Value       string
}

// AgentSecretUpdate changes a secret's name, its description, or its value. An empty
// value keeps the saved one, since the API never returns it.
type AgentSecretUpdate struct {
	Name        string
	Description string
	Value       *string
}
