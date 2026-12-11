package tools

import (
	"context"
	"fmt"

	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/llm"
)

type SandboxClosedError struct{}

func (e *SandboxClosedError) Error() string {
	return "The sandbox is stopped, since this work has ended"
}

// EnsureSandbox creates the sandbox on first use, once, even with parallel tool calls.
func EnsureSandbox(toolContext *agent.AgentContext) error {
	toolContext.SandboxLock.Lock()
	defer toolContext.SandboxLock.Unlock()
	if toolContext.Closed {
		return &SandboxClosedError{}
	}
	if toolContext.SandboxReady {
		return nil
	}
	// Before it exists, since a VM gets its command's environment from its provider
	if provider, ok := toolContext.SandboxProvider.(agent.KeyValueProvider); ok {
		provider.SetSecretEnv(toolContext.Secrets)
	}
	// Set first, so a sandbox that fails to start is still cleaned up
	toolContext.SandboxCreated = true
	if err := toolContext.SandboxProvider.Create(toolContext.TaskID); err != nil {
		return err
	}
	toolContext.SandboxReady = true
	return nil
}

func FormatResult(result agent.CommandResult) string {
	return fmt.Sprintf("exit code: %d\n%s%s", result.ReturnCode, result.Stdout, result.Stderr)
}

// RunCommand runs a shell command in the sandbox and returns its exit code and output.
func RunCommand() agent.ToolBinding {
	return agent.ToolBinding{
		Definition: llm.Tool{
			Type: "function",
			Function: llm.ToolFunction{
				Name:        "run_command",
				Description: "Run a shell command in the sandbox and return its exit code and output. Commands that mention git are refused: use run_github_command for git. The first command starts the sandbox, which can take a while, so only use it to edit files, run code or tests, or search many files.",
				Parameters: map[string]any{
					"type": "object",
					"properties": map[string]any{
						"command": map[string]any{"type": "string", "description": "The shell command to run"},
					},
					"required": []string{"command"},
				},
			},
		},
		Run: func(ctx context.Context, toolContext *agent.AgentContext, args map[string]any) (string, error) {
			command := stringArg(args, "command")
			// So every commit goes through run_github_command, which authors it as Capri
			if MentionsGit(command) {
				return "Refused: run git commands with run_github_command, not run_command", nil
			}
			if err := EnsureSandbox(toolContext); err != nil {
				return "", err
			}
			result := toolContext.SandboxProvider.RunCommand(ctx, toolContext.TaskID, command)
			return FormatResult(result), nil
		},
	}
}

func stringArg(args map[string]any, name string) string {
	value, _ := args[name].(string)
	return value
}
