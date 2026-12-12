package sandbox

import (
	"context"
	"os"
	"os/exec"
	"path/filepath"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/security"
)

// The worker's other variables include API keys, so only these are passed on.
var envNames = []string{
	"HOME", "USER", "LOGNAME", "SHELL", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", "TERM",
}

// WorkspaceSandboxProvider gives each task a folder, but no isolation: its commands run
// directly on this computer as the current user.
type WorkspaceSandboxProvider struct {
	Root string
}

func NewWorkspaceSandboxProvider() *WorkspaceSandboxProvider {
	return &WorkspaceSandboxProvider{Root: WorkspaceRoot()}
}

func (p *WorkspaceSandboxProvider) Instructions() string {
	return `<no_sandbox>
There is no VM: commands run directly on the user's computer, in a folder made for this work, and start instantly. Only create, change or delete files in that folder. Don't read or change anything else in the home folder, such as ~/.ssh, ~/.aws, ~/.config, shell profiles, keychains or browser data. Don't use sudo, install anything globally, change system settings, or stop processes you didn't start, and stop background processes you start. Run scripts from a cloned repository only when the work needs it.
</no_sandbox>`
}

func (p *WorkspaceSandboxProvider) env() []string {
	return workspaceEnv(p.Root, os.LookupEnv, os.Getenv, os.DevNull)
}

// workspaceEnv builds the command environment from an allowlist so the worker's other
// variables (API keys among them) are not passed on.
func workspaceEnv(root string, lookup func(string) (string, bool), get func(string) string, devNull string) []string {
	env := []string{}
	for _, name := range envNames {
		if value, ok := lookup(name); ok {
			env = append(env, name+"="+value)
		}
	}
	path := get("PATH")
	if path == "" {
		path = "/usr/bin:/bin"
	}
	env = append(env,
		"PATH="+path,
		// Keep git from using the user's identity and saved credentials
		"GIT_CONFIG_GLOBAL="+devNull,
		"GIT_CONFIG_NOSYSTEM=1",
		"GIT_TERMINAL_PROMPT=0",
		// Keep git from using a repo that contains the workspace, e.g. in $HOME
		"GIT_CEILING_DIRECTORIES="+root,
	)
	return env
}

func (p *WorkspaceSandboxProvider) Create(id string) error {
	return os.MkdirAll(filepath.Join(p.Root, id), 0o700)
}

func (p *WorkspaceSandboxProvider) RunCommand(ctx context.Context, id string, command string, commandSecrets []agent.SecretEnv) agent.CommandResult {
	workspace := filepath.Join(p.Root, id)
	if info, err := os.Stat(workspace); err != nil || !info.IsDir() {
		return agent.CommandResult{ReturnCode: 1, Stderr: "Create the sandbox first"}
	}
	if leaked := leakedSecretInCommand(command, commandSecrets); leaked != "" {
		return agent.CommandResult{ReturnCode: 1, Stderr: "refused: command contains a secret value (" + leaked + "); pass secrets via sandbox environment instead"}
	}
	execCommand := exec.CommandContext(ctx, "bash", "-lc", withSecrets(commandSecrets, command))
	execCommand.Dir = workspace
	execCommand.Env = p.env()
	execCommand.Stdin = strings.NewReader(prelude(commandSecrets))
	var stdout, stderr strings.Builder
	execCommand.Stdout = &stdout
	execCommand.Stderr = &stderr
	err := execCommand.Run()
	code := 0
	if err != nil {
		if exitError, ok := err.(*exec.ExitError); ok {
			code = exitError.ExitCode()
		} else {
			code = 1
			stderr.WriteString(err.Error())
		}
	}
	return agent.CommandResult{
		ReturnCode: code,
		Stdout:     security.RedactValues(stdout.String(), secretValues(commandSecrets)),
		Stderr:     security.RedactValues(stderr.String(), secretValues(commandSecrets)),
	}
}

// Stop keeps the folder, as Lima does.
func (p *WorkspaceSandboxProvider) Stop(id string) error { return nil }

// Discard has nothing to delete: the folder is the workspace, which outlives the stop.
func (p *WorkspaceSandboxProvider) Discard(id string) error { return nil }
