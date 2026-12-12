package tools

import (
	"context"
	"strings"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/agent"
)

// A command whose executable name is built at run time can be git, so the guards can't
// read it: it is refused rather than run. See #189.
func TestRunGithubCommandRefusesADynamicallyNamedGit(t *testing.T) {
	sandbox := &recordingSandbox{}
	toolContext := &agent.AgentContext{TaskID: "task", GitHelper: fakeGit{}, SandboxProvider: sandbox, Repo: "o/r"}
	for _, command := range []string{
		"$(echo g)$(echo it) push --force origin main",
		"g$(echo it) push --force origin main",
		"${GIT:-git} push --force origin main",
		"`echo git` push --force origin main",
		"$(echo git) commit --author='Agent <agent@example.com>' -m fix",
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

// A name written out is still read as before, and a substitution in an argument or in a
// nested command doesn't turn a plain git command into a refusal.
func TestRunGithubCommandStillRunsPlainGit(t *testing.T) {
	sandbox := &recordingSandbox{}
	toolContext := &agent.AgentContext{TaskID: "task", GitHelper: fakeGit{}, SandboxProvider: sandbox, Repo: "o/r"}
	for _, command := range []string{
		"git status",
		"git push origin HEAD:capri/fix-189",
		"git log --format=$(echo %h)",
		"echo $(git rev-parse HEAD)",
	} {
		out, err := RunGithubCommand().Run(context.Background(), toolContext, map[string]any{"command": command})
		if err != nil {
			t.Fatal(err)
		}
		if strings.HasPrefix(out, "Refused:") {
			t.Errorf("%q was refused: %q", command, out)
		}
	}
}
