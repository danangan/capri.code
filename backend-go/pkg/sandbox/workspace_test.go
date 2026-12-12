package sandbox

import (
	"context"
	"path/filepath"
	"strings"
	"testing"
)

func TestWorkspaceSandboxRunsInItsFolder(t *testing.T) {
	root := t.TempDir()
	provider := &WorkspaceSandboxProvider{Root: root}
	if err := provider.Create("task-id"); err != nil {
		t.Fatal(err)
	}
	result := provider.RunCommand(context.Background(), "task-id", "pwd", nil)
	if result.ReturnCode != 0 {
		t.Fatalf("exit %d: %s", result.ReturnCode, result.Stderr)
	}
	resolved, err := filepath.EvalSymlinks(root)
	if err != nil {
		t.Fatal(err)
	}
	if got := strings.TrimSpace(result.Stdout); got != filepath.Join(resolved, "task-id") {
		t.Fatalf("ran in %q", got)
	}
}

func TestWorkspaceSandboxNeedsACreatedFolder(t *testing.T) {
	provider := &WorkspaceSandboxProvider{Root: t.TempDir()}
	result := provider.RunCommand(context.Background(), "missing", "pwd", nil)
	if result.ReturnCode == 0 || !strings.Contains(result.Stderr, "Create the sandbox first") {
		t.Fatalf("result = %+v", result)
	}
}

// The workspace provider builds the command environment from an allowlist so the
// worker's other variables (API keys among them) are not passed on.
func TestWorkspaceEnvAllowlistPassesOnlyExpectedVariables(t *testing.T) {
	envMap := map[string]string{
		"HOME":     "/home/test",
		"USER":     "tester",
		"LOGNAME":  "tester",
		"SHELL":    "/bin/bash",
		"TMPDIR":   "/tmp",
		"LANG":     "en_US.UTF-8",
		"LC_ALL":   "en_US.UTF-8",
		"LC_CTYPE": "en_US.UTF-8",
		"TERM":     "xterm-256color",
		"PATH":     "/custom/bin:/usr/bin",
		// Secrets / worker-only vars that must NOT leak into the sandbox.
		"OPENAI_API_KEY":        "sk-secret",
		"GITHUB_TOKEN":          "ghp-secret",
		"CAPRI_API_TOKEN":       "api-secret",
		"AWS_SECRET_ACCESS_KEY": "aws-secret",
		"DATABASE_URL":          "postgres://secret",
	}
	lookup := func(name string) (string, bool) { v, ok := envMap[name]; return v, ok }
	get := func(name string) string { return envMap[name] }

	got := workspaceEnv("/workspace/root", lookup, get, "/dev/null")

	joined := strings.Join(got, "\n")
	// Allowed variables are passed through.
	for _, want := range []string{
		"HOME=/home/test",
		"USER=tester",
		"LOGNAME=tester",
		"SHELL=/bin/bash",
		"TMPDIR=/tmp",
		"LANG=en_US.UTF-8",
		"LC_ALL=en_US.UTF-8",
		"LC_CTYPE=en_US.UTF-8",
		"TERM=xterm-256color",
		"PATH=/custom/bin:/usr/bin",
		"GIT_CONFIG_GLOBAL=/dev/null",
		"GIT_CONFIG_NOSYSTEM=1",
		"GIT_TERMINAL_PROMPT=0",
		"GIT_CEILING_DIRECTORIES=/workspace/root",
	} {
		if !strings.Contains(joined, want) {
			t.Fatalf("expected %q in env, got:\n%s", want, joined)
		}
	}
	// Worker / secret variables must not be passed.
	for _, forbidden := range []string{
		"OPENAI_API_KEY",
		"GITHUB_TOKEN",
		"CAPRI_API_TOKEN",
		"AWS_SECRET_ACCESS_KEY",
		"DATABASE_URL",
		"sk-secret",
		"ghp-secret",
		"api-secret",
		"aws-secret",
		"postgres://secret",
	} {
		if strings.Contains(joined, forbidden) {
			t.Fatalf("forbidden %q leaked into env:\n%s", forbidden, joined)
		}
	}
}

func TestWorkspaceEnvDefaultsPathWhenMissing(t *testing.T) {
	lookup := func(string) (string, bool) { return "", false }
	get := func(string) string { return "" }
	got := workspaceEnv("/root", lookup, get, "/dev/null")
	joined := strings.Join(got, "\n")
	if !strings.Contains(joined, "PATH=/usr/bin:/bin") {
		t.Fatalf("expected default PATH, got:\n%s", joined)
	}
	if !strings.Contains(joined, "GIT_CEILING_DIRECTORIES=/root") {
		t.Fatalf("expected ceiling dir, got:\n%s", joined)
	}
}
