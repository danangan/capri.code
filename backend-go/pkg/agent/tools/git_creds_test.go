package tools

import (
	"context"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/agent"
)

// addingCreds adds creds in front of the command's name, like the host's helper does.
func addingCreds(args []string) ([]string, error) {
	return append([]string{args[0], "-c", "credential.helper=store"}, args[1:]...), nil
}

func TestAddCredsLeavesTheRestOfTheCommandAsWritten(t *testing.T) {
	for _, test := range []struct{ command, want string }{
		{"git log > changes.txt", "git -c credential.helper=store log > changes.txt"},
		{"git log >> changes.txt", "git -c credential.helper=store log >> changes.txt"},
		{"git diff 2>&1 | head -5", "git -c credential.helper=store diff 2>&1 | head -5"},
		{"git log --oneline -5 2>/dev/null", "git -c credential.helper=store log --oneline -5 2>/dev/null"},
		{"git status && ls *.md", "git -c credential.helper=store status && ls *.md"},
		{"git status; echo $HOME", "git -c credential.helper=store status; echo $HOME"},
		{
			`echo "branch: $(git rev-parse --abbrev-ref HEAD)"`,
			`echo "branch: $(git -c credential.helper=store rev-parse --abbrev-ref HEAD)"`,
		},
		{`for f in *.go; do git add "$f"; done`, `for f in *.go; do git -c credential.helper=store add "$f"; done`},
		{"git commit -m 'a b' --allow-empty", "git -c credential.helper=store commit -m 'a b' --allow-empty"},
		{"ls .git > out.txt", "ls .git > out.txt"},
	} {
		got, err := AddCreds(test.command, addingCreds)
		if err != nil {
			t.Fatal(err)
		}
		if got != test.want {
			t.Errorf("AddCreds(%q) = %q, want %q", test.command, got, test.want)
		}
	}
}

func TestRunGithubCommandKeepsRedirectionsAndExpansionsWorking(t *testing.T) {
	if _, err := exec.LookPath("git"); err != nil {
		t.Skip("git isn't installed")
	}
	dir := t.TempDir()
	sandbox := &shellSandbox{dir: dir}
	toolContext := &agent.AgentContext{TaskID: "task", GitHelper: capriHelper(), SandboxProvider: sandbox}
	run := func(command string) string {
		t.Helper()
		out, err := RunGithubCommand().Run(context.Background(), toolContext, map[string]any{"command": command})
		if err != nil {
			t.Fatal(err)
		}
		return out
	}
	run("git init -q")
	run("git commit -q --allow-empty -m first")
	run("git commit -q --allow-empty -m second")

	// > writes the file, and nothing goes to stdout
	if out := run("git log --format=%s > changes.txt"); strings.Contains(out, "first") {
		t.Fatalf("the output wasn't redirected: %q", out)
	}
	changes, err := os.ReadFile(filepath.Join(dir, "changes.txt"))
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(changes), "first") {
		t.Fatalf("changes.txt = %q", changes)
	}

	// >> appends instead of replacing
	run("git log --format=%s >> changes.txt")
	appended, err := os.ReadFile(filepath.Join(dir, "changes.txt"))
	if err != nil {
		t.Fatal(err)
	}
	if strings.Count(string(appended), "second") != 2 {
		t.Fatalf("changes.txt wasn't appended to: %q", appended)
	}

	// 2>&1 and a pipe work, and the command runs in the foreground
	if out := run("git diff 2>&1 | head -5"); !strings.Contains(out, "exit code: 0") {
		t.Fatalf("git diff 2>&1 | head -5 = %q", out)
	}

	// 2>/dev/null isn't handed to the command as an argument
	if out := run("git log --oneline -5 2>/dev/null"); strings.Contains(out, "ambiguous") {
		t.Fatalf("the redirection was passed on: %q", out)
	}

	// globs, ; and $VAR are left to the shell
	if err := os.WriteFile(filepath.Join(dir, "a.md"), []byte("a\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	if out := run("git status && ls *.md"); !strings.Contains(out, "a.md") {
		t.Fatalf("ls *.md = %q", out)
	}
	if out := run("git status; echo $HOME"); !strings.Contains(out, os.Getenv("HOME")) {
		t.Fatalf("echo $HOME = %q", out)
	}

	// $(...) runs as a command substitution, and its output reaches the shell
	out := run(`echo "branch: $(git rev-parse --abbrev-ref HEAD)"`)
	if !strings.Contains(out, "branch: ") || strings.Contains(out, "$(") {
		t.Fatalf("the command substitution didn't run: %q", out)
	}
}
