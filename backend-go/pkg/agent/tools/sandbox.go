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
				Description: "Run a shell command in the sandbox and return its exit code and output. Use it to edit files, run code or tests, or search many files. git and gh work, but use run_github_command for git commands that need credentials and run_gh_command for gh commands that need the user's token. The first command starts the sandbox, which can take a while. Pass the command as it would be typed in a shell, without quotes around the whole command.",
				Parameters: map[string]any{
					"type": "object",
					"properties": map[string]any{
						"command": map[string]any{"type": "string", "description": "The shell command to run, without quotes around it"},
					},
					"required": []string{"command"},
				},
			},
		},
		Run: func(ctx context.Context, toolContext *agent.AgentContext, args map[string]any) (string, error) {
			command := unquote(stringArg(args, "command"))
			if err := EnsureSandbox(toolContext); err != nil {
				return "", err
			}
			result := toolContext.SandboxProvider.RunCommand(ctx, toolContext.TaskID, command, nil)
			return FormatResult(result), nil
		},
	}
}

// unquote drops a pair of quotes around a value, which some models add even though
// arguments aren't run through a shell. Without it, gh sees "issue" as the command, and
// a quoted shell command runs as one word, quotes included.
func unquote(value string) string {
	if len(value) < 2 {
		return value
	}
	first, last := value[0], value[len(value)-1]
	if first == last && (first == '"' || first == '\'') {
		return value[1 : len(value)-1]
	}
	return value
}

// stringArg returns args[name] as a string.
func stringArg(args map[string]any, name string) string {
	value, _ := args[name].(string)
	return value
}
