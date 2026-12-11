// Package agent has the agent loop, its tools and prompts.
package agent

import (
	"context"
	"log/slog"
	"sync"
)

type CommandResult struct {
	ReturnCode int
	Stdout     string
	Stderr     string
}

// SandboxProvider is the protocol a sandbox implements. Instructions is added to the
// system prompt.
type SandboxProvider interface {
	Instructions() string
	Create(id string) error
	Stop(id string) error
	RunCommand(ctx context.Context, id string, command string) CommandResult
}

// SecretEnv is a secret the user saved in Settings, which the sandbox's commands find
// as an environment variable. Its value never reaches the agent.
type SecretEnv struct {
	Name  string
	Value string
}

// SecretMeta describes a saved secret for the agent without exposing its value.
type SecretMeta struct {
	Name        string
	Description string
	// SetInEnv is whether this secret is present in this run's sandbox environment.
	SetInEnv bool
}

// KeyValueProvider is a sandbox that hands its commands the secrets as environment
// variables. The workspace one doesn't, since its commands run on the user's computer,
// where the agent could read what it shouldn't.
type KeyValueProvider interface {
	SetSecretEnv([]SecretEnv)
}

// GitHelper is the protocol the GitHub helper implements.
type GitHelper interface {
	Request(method, url string, payload any) (any, error)
	AuthCommand(args []string) ([]string, error)
	IdentityCommand(args []string) []string
	DefaultBranch(repo string) (string, error)
}

type AgentContext struct {
	TaskID          string
	Repo            string
	GitHelper       GitHelper
	SandboxProvider SandboxProvider
	BaseBranch      *string
	// Set before the provider creates the sandbox, so a failed start is still cleaned up
	SandboxCreated bool
	SandboxReady   bool
	// Set by Close, after which no sandbox may be created
	Closed bool
	// Todos is the agent's todo list, from the write_todos tool.
	Todos []map[string]any
	// Secrets are what the sandbox's commands find in the environment, as the user
	// saved them when this run or reply started, without their values.
	Secrets []SecretEnv
	// SecretMetas describes saved secrets (name/description only) so the agent can
	// discover what is available without seeing values.
	SecretMetas []SecretMeta
	// RetainSandbox keeps the VM on disk when the work ends, so a task can be retried
	// from it, and lets the cleanup worker delete it later. A chat doesn't: it uses the
	// same VM name for its next reply, so it discards its VM when the agent is retired.
	RetainSandbox bool
	SandboxLock   sync.Mutex
}

// Close stops the sandbox, if the agent created it. It waits for one that's starting,
// and no tool call can create another after. A retained sandbox is only stopped, so its
// files are still there. Otherwise the VM goes, as the workspace folder always does.
func (c *AgentContext) Close() {
	c.SandboxLock.Lock()
	c.Closed = true
	c.SandboxLock.Unlock()
	if !c.SandboxCreated {
		return
	}
	defer func() {
		if recovered := recover(); recovered != nil {
			slog.Error("Failed to stop the sandbox", "task", c.TaskID, "panic", recovered)
		}
	}()
	if c.RetainSandbox {
		if err := c.SandboxProvider.Stop(c.TaskID); err != nil {
			slog.Error("Failed to stop the sandbox", "task", c.TaskID, "err", err)
		}
		return
	}
	if discarding, ok := c.SandboxProvider.(SandboxDiscarder); ok {
		if err := discarding.Discard(c.TaskID); err != nil {
			slog.Error("Failed to delete the sandbox", "task", c.TaskID, "err", err)
		}
		return
	}
	if err := c.SandboxProvider.Stop(c.TaskID); err != nil {
		slog.Error("Failed to stop the sandbox", "task", c.TaskID, "err", err)
	}
}

// SandboxDiscarder is a sandbox that can delete a VM in any state. Stop only stops it,
// so a chat that drops its VM needs this.
type SandboxDiscarder interface {
	Discard(id string) error
}

// AgentContextScope makes a run's context. Close it to stop the sandbox
// afterwards, if the agent created it.
func AgentContextScope(id, repo string, gitHelper GitHelper, provider SandboxProvider, baseBranch *string) *AgentContext {
	return &AgentContext{
		TaskID: id, Repo: repo, GitHelper: gitHelper, SandboxProvider: provider, BaseBranch: baseBranch,
	}
}
