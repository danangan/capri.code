package tools

import (
	"context"
	"os/exec"
	"strings"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/git"
	"github.com/danangan/capri/backend-go/pkg/settings"
)

const (
	capriName  = "Capri"
	capriEmail = "367173893+capri-bot@users.noreply.github.com"
)

func capriHelper() *git.GitHubHelper {
	return git.NewGitHubHelper(func() (settings.GitHubConfig, error) {
		return settings.GitHubConfig{APIToken: "token"}, nil
	}, capriName, capriEmail)
}

// shellSandbox runs commands with sh in a folder, like the sandbox does.
type shellSandbox struct{ dir string }

func (*shellSandbox) Instructions() string { return "" }
func (*shellSandbox) Create(string) error  { return nil }
func (*shellSandbox) Stop(string) error    { return nil }
func (*shellSandbox) Discard(string) error { return nil }
func (s *shellSandbox) RunCommand(_ context.Context, _ string, command string, commandSecrets []agent.SecretEnv) agent.CommandResult {
	cmd := exec.Command("sh", "-c", command)
	cmd.Dir = s.dir
	cmd.Stdin = strings.NewReader(preludeForTest(commandSecrets))
	output, err := cmd.CombinedOutput()
	code := 0
	if err != nil {
		code = 1
	}
	return agent.CommandResult{ReturnCode: code, Stdout: string(output)}
}

func preludeForTest(secrets []agent.SecretEnv) string {
	var b strings.Builder
	for _, s := range secrets {
		b.WriteString("export " + s.Name + "='" + strings.ReplaceAll(s.Value, "'", `'"'"'`) + "'\n")
	}
	return b.String()
}
func TestCommitsAreAuthoredAsCapriWhateverIdentityTheCommandSets(t *testing.T) {
	if _, err := exec.LookPath("git"); err != nil {
		t.Skip("git isn't installed")
	}
	sandbox := &shellSandbox{dir: t.TempDir()}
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
	commits := []string{
		"git commit -q --allow-empty -m plain",
		"git -c user.name=agent -c user.email=agent@example.com commit -q --allow-empty -m with-c",
		"git config user.name agent && git config user.email agent@example.com && git commit -q --allow-empty -m with-config",
		"GIT_AUTHOR_NAME=agent GIT_AUTHOR_EMAIL=agent@example.com GIT_COMMITTER_EMAIL=agent@example.com git commit -q --allow-empty -m with-env",
	}
	for _, command := range commits {
		run(command)
	}
	log := run("git log --format=%an/%ae/%cn/%ce")
	want := strings.Join([]string{capriName, capriEmail, capriName, capriEmail}, "/")
	if count := strings.Count(log, want); count != len(commits) {
		t.Fatalf("want %d commits by %s, got:\n%s", len(commits), want, log)
	}
}

func TestRunGithubCommandRefusesOtherIdentities(t *testing.T) {
	sandbox := &recordingSandbox{}
	toolContext := &agent.AgentContext{TaskID: "task", GitHelper: capriHelper(), SandboxProvider: sandbox}
	for _, command := range []string{
		"git commit --author='Agent <agent@example.com>' -m fix",
		"git commit --author 'Agent <agent@example.com>' -m fix",
		"sudo git commit -m fix",
		"/usr/bin/git commit -m fix",
		`git add . && bash -c "git commit -m fix"`,
	} {
		out, err := RunGithubCommand().Run(context.Background(), toolContext, map[string]any{"command": command})
		if err != nil {
			t.Fatal(err)
		}
		if !strings.HasPrefix(out, "Refused:") {
			t.Errorf("%q wasn't refused: %q", command, out)
		}
	}
	if len(sandbox.commands) != 0 {
		t.Errorf("refused commands ran: %q", sandbox.commands)
	}
}

func TestRunGithubCommandRefusesPushesHiddenBehindAssignments(t *testing.T) {
	sandbox := &recordingSandbox{}
	// fakeGit reports main as the default branch, so a push to it is refused
	toolContext := &agent.AgentContext{TaskID: "task", GitHelper: fakeGit{}, SandboxProvider: sandbox, Repo: "o/r"}
	refused := map[string]string{
		"CI=1 git push --force origin main":                    "force-pushing",
		"CI=1 git push origin :main":                           "deleting remote branches or tags",
		"CI=1 git push --delete origin main":                   "`git push --delete`, which can delete",
		"CI=1 git push origin HEAD:main":                       "a push to main, the base or default branch",
		"GIT_TRACE=1 git push --mirror":                        "`git push --mirror`",
		"CI=1 git -c push.default=current push origin feature": "setting push.default",
	}
	for command, want := range refused {
		out, err := RunGithubCommand().Run(context.Background(), toolContext, map[string]any{"command": command})
		if err != nil {
			t.Fatal(err)
		}
		if !strings.HasPrefix(out, "Refused:") || !strings.Contains(out, want) {
			t.Errorf("%q wasn't refused for %q: %q", command, want, out)
		}
		bare := strings.TrimPrefix(command, "CI=1 ")
		bare = strings.TrimPrefix(bare, "GIT_TRACE=1 ")
		bareOut, err := RunGithubCommand().Run(context.Background(), toolContext, map[string]any{"command": bare})
		if err != nil {
			t.Fatal(err)
		}
		if out != bareOut {
			t.Errorf("%q got %q, but its bare form got %q", command, out, bareOut)
		}
	}
	if len(sandbox.commands) != 0 {
		t.Errorf("refused commands ran: %q", sandbox.commands)
	}
}

// A command on the next line runs as its own command, so a push there is refused like a
// bare one. A heredoc leaves the same shape by accident: its body is data, and the
// command written after it still runs.
func TestRunGithubCommandRefusesPushesOnALaterLine(t *testing.T) {
	sandbox := &recordingSandbox{}
	toolContext := &agent.AgentContext{TaskID: "task", GitHelper: fakeGit{}, SandboxProvider: sandbox, Repo: "o/r"}
	for command, want := range map[string]string{
		"git status\ngit push --force origin main":                      "force-pushing",
		"git status\r\ngit push --force origin main":                    "force-pushing",
		"git status\ngit push origin main":                              "a push to main, the base or default branch",
		"git status\ngit push origin :feature":                          "deleting remote branches or tags",
		"git status\ngit -c push.default=current push origin f":         "setting push.default",
		"git commit -F - <<EOF\nmsg\nEOF\ngit push --force origin main": "force-pushing",
		"cat > msg.txt <<EOF\ngit is a word\nEOF\ngit push origin main": "a push to main, the base or default branch",
	} {
		out, err := RunGithubCommand().Run(context.Background(), toolContext, map[string]any{"command": command})
		if err != nil {
			t.Fatal(err)
		}
		if !strings.HasPrefix(out, "Refused:") || !strings.Contains(out, want) {
			t.Errorf("%q wasn't refused for %q: %q", command, want, out)
		}
	}
	if len(sandbox.commands) != 0 {
		t.Errorf("refused commands ran: %q", sandbox.commands)
	}
}

// A keyword in front of a git command does not change which command runs, so a push
// written that way is refused like a bare one and nothing runs.
func TestRunGithubCommandRefusesPushesBehindKeywords(t *testing.T) {
	sandbox := &recordingSandbox{}
	toolContext := &agent.AgentContext{TaskID: "task", GitHelper: fakeGit{}, SandboxProvider: sandbox, Repo: "o/r"}
	for _, command := range []string{
		"if true; then git push --force origin f; fi",
		"for i in 1; do git push --force origin f; done",
		"while true; do git push --force origin f; break; done",
		"{ git push --force origin f; }",
		"! git push --force origin f",
		"time git push --force origin f",
		"if true; then git -c push.default=current push origin f; fi",
	} {
		out, err := RunGithubCommand().Run(context.Background(), toolContext, map[string]any{"command": command})
		if err != nil {
			t.Fatal(err)
		}
		if !strings.HasPrefix(out, "Refused:") {
			t.Errorf("%q was not refused: %q", command, out)
		}
	}
	if len(sandbox.commands) != 0 {
		t.Errorf("refused commands ran: %q", sandbox.commands)
	}
}

func TestRunGithubCommandRunsGitBehindAssignmentsThatPushNowhere(t *testing.T) {
	sandbox := &recordingSandbox{}
	toolContext := &agent.AgentContext{TaskID: "task", GitHelper: fakeGit{}, SandboxProvider: sandbox, Repo: "o/r"}
	for _, command := range []string{
		"CI=1 git status",
		"FOO=1 git push origin HEAD:capri/fix",
	} {
		out, err := RunGithubCommand().Run(context.Background(), toolContext, map[string]any{"command": command})
		if err != nil {
			t.Fatal(err)
		}
		if strings.HasPrefix(out, "Refused:") {
			t.Errorf("%q was refused: %q", command, out)
		}
	}
	if len(sandbox.commands) != 2 {
		t.Fatalf("want 2 commands run, got %q", sandbox.commands)
	}
	if !strings.Contains(sandbox.commands[0], "git status") || !strings.Contains(sandbox.commands[1], "git push origin HEAD:capri/fix") {
		t.Errorf("the assignments were dropped: %q", sandbox.commands)
	}
}

func TestRunCommandDropsQuotesAroundTheWholeCommand(t *testing.T) {
	sandbox := &recordingSandbox{}
	toolContext := &agent.AgentContext{TaskID: "task", SandboxProvider: sandbox}
	quoted := `"git clone https://github.com/danangan/capri.code.git ."`
	out, err := RunCommand().Run(context.Background(), toolContext, map[string]any{"command": quoted})
	if err != nil {
		t.Fatal(err)
	}
	if strings.HasPrefix(out, "Refused:") {
		t.Fatalf("refused: %s", out)
	}
	want := "git clone https://github.com/danangan/capri.code.git ."
	if len(sandbox.commands) != 1 || sandbox.commands[0] != want {
		t.Fatalf("ran %q, want %q", sandbox.commands, want)
	}
}

func TestRunGithubCommandDropsQuotesAroundTheWholeCommand(t *testing.T) {
	sandbox := &recordingSandbox{}
	toolContext := &agent.AgentContext{TaskID: "task", GitHelper: capriHelper(), SandboxProvider: sandbox}
	out, err := RunGithubCommand().Run(context.Background(), toolContext, map[string]any{"command": `"git status"`})
	if err != nil {
		t.Fatal(err)
	}
	if strings.HasPrefix(out, "Refused:") {
		t.Fatalf("refused: %s", out)
	}
	if len(sandbox.commands) != 1 {
		t.Fatalf("ran %q, want one command", sandbox.commands)
	}
	if !strings.Contains(sandbox.commands[0], "git status") || strings.Contains(sandbox.commands[0], `"git status"`) {
		t.Errorf("the quotes reached the sandbox: %s", sandbox.commands[0])
	}
}

func TestRunCommandRunsGitAndGh(t *testing.T) {
	sandbox := &recordingSandbox{}
	toolContext := &agent.AgentContext{TaskID: "task", SandboxProvider: sandbox}
	commands := []string{
		"git commit -m fix",
		"cd repo && git status",
		"git push origin HEAD:capri/fix",
		`bash -c "git log"`,
		"gh pr list -R owner/name",
	}
	for _, command := range commands {
		out, err := RunCommand().Run(context.Background(), toolContext, map[string]any{"command": command})
		if err != nil {
			t.Fatal(err)
		}
		if strings.HasPrefix(out, "Refused:") {
			t.Errorf("%q was refused: %q", command, out)
		}
	}
	if len(sandbox.commands) != len(commands) {
		t.Fatalf("ran %q, want the %d commands", sandbox.commands, len(commands))
	}
	for i, command := range commands {
		if sandbox.commands[i] != command {
			t.Errorf("ran %q, want %q", sandbox.commands[i], command)
		}
	}
}

func TestRunGithubCommandRunGuards(t *testing.T) {
	// fakeGit reports "main" as the default branch, so a push to main is refused.
	toolContext := func(sandbox agent.SandboxProvider) *agent.AgentContext {
		return &agent.AgentContext{TaskID: "task", GitHelper: fakeGit{}, SandboxProvider: sandbox, Repo: "o/r"}
	}

	type testCase struct {
		name    string
		command string
		// wantRefusal is the exact refusal text. Empty means the command must run.
		wantRefusal string
		// wantRan is whether the command should reach the sandbox. For refused
		// commands this must be false; for accepted ones it must be true.
		wantRan bool
	}

	cases := []testCase{
		// Today's behavior recorded deliberately: empty/whitespace-only commands
		// and a malformed (unterminated-quote) non-push command are not refused by
		// the tool; they are passed to the sandbox as written.
		{name: "empty command passes through", command: "", wantRan: true},
		{name: "whitespace-only command passes through", command: "   ", wantRan: true},
		{name: "unterminated quoting non-push passes through", command: "git log \"unterminated", wantRan: true},

		// Accepted: env-assignment-prefixed and plain non-push git commands run.
		{name: "env-assignment-prefixed non-push runs", command: "CI=1 git status", wantRan: true},
		{name: "allowed non-push git command runs", command: "git status", wantRan: true},
		{name: "push to named non-protected branch runs", command: "git push origin HEAD:capri/fix", wantRan: true},

		// Guarded push cases (refused at the tool level, never reach sandbox).
		{
			name:        "force push is refused",
			command:     "git push --force origin feature",
			wantRefusal: "Refused: force-pushing isn't allowed. Push your work to a new branch, such as `git push origin HEAD:capri/<short-name>`.",
		},
		{
			name:        "push to default branch is refused",
			command:     "git push origin main",
			wantRefusal: "Refused: a push to main, the base or default branch isn't allowed. Push your work to a new branch, such as `git push origin HEAD:capri/<short-name>`.",
		},
		{
			name:        "delete refspec push is refused",
			command:     "git push origin :feature",
			wantRefusal: "Refused: deleting remote branches or tags isn't allowed. Push your work to a new branch, such as `git push origin HEAD:capri/<short-name>`.",
		},
		{
			name:        "push --delete is refused",
			command:     "git push --delete origin feature",
			wantRefusal: "Refused: `git push --delete`, which can delete or overwrite remote branches isn't allowed. Push your work to a new branch, such as `git push origin HEAD:capri/<short-name>`.",
		},
		{
			name:        "branchless push is refused",
			command:     "git push x",
			wantRefusal: "Refused: a push without a branch, since it could go to the base branch isn't allowed. Push your work to a new branch, such as `git push origin HEAD:capri/<short-name>`.",
		},
		{
			name:        "branchless push with unterminated quoting is refused",
			command:     "git push \"unterminated",
			wantRefusal: "Refused: a push without a branch, since it could go to the base branch isn't allowed. Push your work to a new branch, such as `git push origin HEAD:capri/<short-name>`.",
		},

		// Identity/indirection guards (refused at the tool level).
		{
			name:        "author flag is refused",
			command:     "git commit --author='Agent <agent@example.com>' -m fix",
			wantRefusal: "Refused: commits are authored as Capri, so don't pass --author",
		},
		{
			name:        "git behind sudo is refused",
			command:     "sudo git commit -m fix",
			wantRefusal: "Refused: start each git command with git, not through another command or path",
		},
		{
			name:        "git behind bash -c is refused",
			command:     "git add . && bash -c \"git commit -m fix\"",
			wantRefusal: "Refused: start each git command with git, not through another command or path",
		},
	}

	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			sandbox := &recordingSandbox{}
			out, err := RunGithubCommand().Run(context.Background(), toolContext(sandbox), map[string]any{"command": tc.command})
			if err != nil {
				t.Fatalf("Run returned error: %v", err)
			}
			if tc.wantRefusal != "" {
				if out != tc.wantRefusal {
					t.Fatalf("refusal = %q, want %q", out, tc.wantRefusal)
				}
				if len(sandbox.commands) != 0 {
					t.Fatalf("refused command reached sandbox: %q", sandbox.commands)
				}
				return
			}
			if !tc.wantRan {
				t.Fatalf("test case must set wantRefusal or wantRan")
			}
			if strings.HasPrefix(out, "Refused:") {
				t.Fatalf("command was refused: %q", out)
			}
			if len(sandbox.commands) != 1 {
				t.Fatalf("command did not reach sandbox once, got %q", sandbox.commands)
			}
		})
	}
}

func TestRunCommandRunPassesThroughCommands(t *testing.T) {
	// RunCommand does not apply git push/identity guards (those belong to
	// run_github_command); it passes commands through to the sandbox. This test
	// records that boundary at the Run() level so a refactor changes it deliberately.
	sandbox := &recordingSandbox{}
	toolContext := &agent.AgentContext{TaskID: "task", SandboxProvider: sandbox}

	for _, command := range []string{
		"echo hello",
		"git status",
		"cd repo && git status",
		"git push origin HEAD:capri/fix",
		"gh pr list -R owner/name",
		`bash -c "git log"`,
	} {
		sandbox.commands = nil
		out, err := RunCommand().Run(context.Background(), toolContext, map[string]any{"command": command})
		if err != nil {
			t.Fatalf("%q: Run returned error: %v", command, err)
		}
		if strings.HasPrefix(out, "Refused:") {
			t.Fatalf("%q was refused by run_command: %q", command, out)
		}
		if len(sandbox.commands) != 1 || sandbox.commands[0] != command {
			t.Fatalf("%q reached sandbox as %q", command, sandbox.commands)
		}
	}
}
