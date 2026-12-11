package agent

import (
	"context"
	"strings"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/skills"
)

func testSkillList() []skills.Skill {
	return []skills.Skill{{Name: "review-code", Description: "Use it for review-code"}}
}

// The agent searches for a skill itself, so the prompt says the tools exist, and doesn't
// list every skill's description.
func TestJoinPromptsDoesntListSkills(t *testing.T) {
	got := JoinPrompts(nil, "", nil, testSkillList())
	if strings.Contains(got, "review-code") {
		t.Fatalf("the prompt names a skill:\n%s", got)
	}
	for _, want := range []string{"list_all_skills", "find_skills", "load_skills"} {
		if !strings.Contains(got, want) {
			t.Fatalf("the prompt doesn't mention %s:\n%s", want, got)
		}
	}
}

func TestJoinPromptsLeavesOutSkillsWithoutAny(t *testing.T) {
	if got := JoinPrompts(nil, "", nil, nil); strings.Contains(got, "find_skills") {
		t.Fatalf("the prompt mentions skills when there are none:\n%s", got)
	}
}

// The agent needs the names to use them, and must never be given the values.
func TestSecretsPromptNamesTheVariablesWithoutValues(t *testing.T) {
	got := SecretsPrompt([]SecretEnv{{Name: "OPENAI_API_KEY", Value: "sk-test-value"}})
	if !strings.Contains(got, "OPENAI_API_KEY") {
		t.Fatalf("the prompt doesn't name the variable:\n%s", got)
	}
	if strings.Contains(got, "sk-test-value") {
		t.Fatalf("the prompt has the value:\n%s", got)
	}
	if !strings.Contains(got, "list_secrets") {
		t.Fatalf("the prompt doesn't tell the agent to use list_secrets:\n%s", got)
	}
}

func TestSecretsPromptIsLeftOutWithoutSecrets(t *testing.T) {
	if got := SecretsPrompt(nil); got != "" {
		t.Fatalf("got %q", got)
	}
}

// The workspace provider's commands run on the user's computer, where the secrets are
// never set, so the agent isn't told they are.
func TestSecretsPromptForLeavesThemOutWithoutASandbox(t *testing.T) {
	secrets := []SecretEnv{{Name: "OPENAI_API_KEY", Value: "sk-test-value"}}
	if got := SecretsPromptFor(promptTestProvider{}, secrets); got != "" {
		t.Fatalf("got %q", got)
	}
}

// A sandbox that runs the command somewhere else, without the secrets.
type promptTestProvider struct{}

func (promptTestProvider) Instructions() string { return "" }
func (promptTestProvider) Create(string) error  { return nil }
func (promptTestProvider) Stop(string) error    { return nil }
func (promptTestProvider) Discard(string) error { return nil }
func (promptTestProvider) RunCommand(context.Context, string, string) CommandResult {
	return CommandResult{}
}

// A task run's agent reads its own run and the earlier ones, so the prompt names them.
func TestRunContextPromptOnlyWithTheTools(t *testing.T) {
	withTools := []ToolBinding{{
		Definition: llm.Tool{Function: llm.ToolFunction{Name: "get_current_run"}},
	}}
	if !HasRunContextTools(withTools) {
		t.Fatal("get_current_run isn't recognized")
	}
	if HasRunContextTools(nil) {
		t.Fatal("tools are recognized without any")
	}
	for _, name := range []string{"get_current_run", "get_previous_runs", "get_run_detail"} {
		if !strings.Contains(RunContextPrompt, name) {
			t.Fatalf("the prompt doesn't mention %s:\n%s", name, RunContextPrompt)
		}
	}
}

// A chat whose agent can change tasks reads what the tools do, and one without them
// doesn't, so it never promises a task it can't make.
func TestTaskToolsPromptMentionsConfirmation(t *testing.T) {
	lower := strings.ToLower(TaskToolsPrompt)
	if !strings.Contains(lower, "confirm") {
		t.Fatalf("the task tools prompt should mention confirmation:\n%s", TaskToolsPrompt)
	}
	if !strings.Contains(lower, "cancel") {
		t.Fatalf("the task tools prompt should say what happens on cancel:\n%s", TaskToolsPrompt)
	}
}

func TestTaskToolsPromptOnlyWithTheTools(t *testing.T) {
	withTools := []ToolBinding{{
		Definition: llm.Tool{Function: llm.ToolFunction{Name: "create_task"}},
	}}
	if !HasTaskTools(withTools) {
		t.Fatal("create_task isn't recognized")
	}
	if HasTaskTools([]ToolBinding{{Definition: llm.Tool{Function: llm.ToolFunction{Name: "list_tasks"}}}}) {
		t.Fatal("list_tasks is recognized as the task tools")
	}
	for _, name := range []string{"create_task", "edit_task"} {
		if !strings.Contains(TaskToolsPrompt, name) {
			t.Fatalf("the prompt doesn't mention %s:\n%s", name, TaskToolsPrompt)
		}
	}
}
