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
	result := provider.RunCommand(context.Background(), "task-id", "pwd")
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
	result := provider.RunCommand(context.Background(), "missing", "pwd")
	if result.ReturnCode == 0 || !strings.Contains(result.Stderr, "Create the sandbox first") {
		t.Fatalf("result = %+v", result)
	}
}
