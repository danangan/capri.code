// Package agent mirrors core/agent: the agent loop, its tools and prompts.
package agent

import (
	"context"
	"log"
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

// GitHelper is the protocol the GitHub helper implements.
type GitHelper interface {
	Request(method, url string, payload any) (any, error)
	AuthCommand(args []string) ([]string, error)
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
	Todos       []map[string]any
	SandboxLock sync.Mutex
}

// Close stops the sandbox, if the agent created it. It waits for one that's starting,
// and no tool call can create another after.
func (c *AgentContext) Close() {
	c.SandboxLock.Lock()
	c.Closed = true
	c.SandboxLock.Unlock()
	if c.SandboxCreated {
		defer func() {
			if recovered := recover(); recovered != nil {
				log.Printf("Failed to stop sandbox %s: %v", c.TaskID, recovered)
			}
		}()
		if err := c.SandboxProvider.Stop(c.TaskID); err != nil {
			log.Printf("Failed to stop sandbox %s: %v", c.TaskID, err)
		}
	}
}

// AgentContextScope mirrors agent.context.agent_context: it stops the sandbox
// afterwards, if the agent created it.
func AgentContextScope(id, repo string, gitHelper GitHelper, provider SandboxProvider, baseBranch *string) *AgentContext {
	return &AgentContext{
		TaskID: id, Repo: repo, GitHelper: gitHelper, SandboxProvider: provider, BaseBranch: baseBranch,
	}
}
