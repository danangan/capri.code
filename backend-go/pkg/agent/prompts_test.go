package agent

import (
	"context"
	"strings"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/settings"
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
func (promptTestProvider) RunCommand(context.Context, string, string, []SecretEnv) CommandResult {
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

// The signature shows the first 5 characters of an id, and links with the whole one, so a
// reader can tell which pull request came from which item and open it.
func TestSignatureLinesLinkTheFullIDAndShowFiveCharacters(t *testing.T) {
	taskID := "1b9d6bcd-bbfd-4b2d-9b5d-ab8dfbbd4bed"
	runID := "3f2a7c10-9e4d-4b8a-8f21-1c5d6e7f8a90"
	chatID := "9c8b7a65-4321-4fed-8cba-9876543210fe"
	if got := SignatureID(taskID); got != "1b9d6" {
		t.Fatalf("short id = %q", got)
	}

	run := TaskRunSignature(taskID, runID, true)
	for _, want := range []string{
		"Authored by: Capri\n",
		"Task: [1b9d6](capri://tasks/" + taskID + ")",
		"Run: [3f2a7](capri://runs/" + runID + ")",
	} {
		if !strings.Contains(run, want) {
			t.Fatalf("the task run's signature is missing %q:\n%s", want, run)
		}
	}
	if strings.Contains(run, "Chat:") {
		t.Fatalf("a task run's signature names a chat:\n%s", run)
	}

	chat := ChatSignature(chatID, true)
	for _, want := range []string{
		"Authored by: Capri\n",
		"Chat: [9c8b7](capri://chats/" + chatID + ")",
	} {
		if !strings.Contains(chat, want) {
			t.Fatalf("the chat's signature is missing %q:\n%s", want, chat)
		}
	}
	for _, unwanted := range []string{"Task:", "Run:"} {
		if strings.Contains(chat, unwanted) {
			t.Fatalf("a chat's signature names a %s:\n%s", unwanted, chat)
		}
	}
}

// An id shorter than 5 characters is shown whole rather than cut.
func TestSignatureIDShowsAShortIDWhole(t *testing.T) {
	if got := SignatureID("abc"); got != "abc" {
		t.Fatalf("got %q", got)
	}
}

// A task run's prompt ends with the task and the run it can be traced back to.
func TestTaskAgentPromptEndsWithItsSignature(t *testing.T) {
	taskID := "1b9d6bcd-bbfd-4b2d-9b5d-ab8dfbbd4bed"
	runID := "3f2a7c10-9e4d-4b8a-8f21-1c5d6e7f8a90"
	taskAgent := NewTaskAgent(
		taskID, runID, "gpt-test", nil, "Do the thing", settings.LLMConfig{}, 0,
		nil, promptTestProvider{}, nil, false, "https://github.com", "https://api.github.com",
		nil, nil, nil, nil, nil, nil, true,
	)
	if !strings.HasSuffix(taskAgent.SystemPrompt, strings.TrimSpace(TaskRunSignature(taskID, runID, true))) {
		t.Fatalf("the prompt doesn't end with the signature:\n%s", taskAgent.SystemPrompt)
	}
	if strings.Contains(taskAgent.SystemPrompt, "Chat:") {
		t.Fatalf("a task run's prompt names a chat:\n%s", taskAgent.SystemPrompt)
	}
}

// A chat's prompt ends with the chat its pull requests can be traced back to.
func TestChatAgentPromptEndsWithItsSignature(t *testing.T) {
	chatID := "9c8b7a65-4321-4fed-8cba-9876543210fe"
	chatAgent := NewChatAgent(
		chatID, nil, nil, "gpt-test", ChatAgentConfig{}, nil, promptTestProvider{},
		nil, nil, nil, "https://github.com", "https://api.github.com", nil, nil, true,
	)
	if !strings.HasSuffix(chatAgent.SystemPrompt, strings.TrimSpace(ChatSignature(chatID, true))) {
		t.Fatalf("the prompt doesn't end with the signature:\n%s", chatAgent.SystemPrompt)
	}
	if strings.Contains(chatAgent.SystemPrompt, "Task:") {
		t.Fatalf("a chat's prompt names a task:\n%s", chatAgent.SystemPrompt)
	}
}

// With the ids off, the signature on a pull request is the author line alone, and the
// prompt asks for the ids nowhere.
func TestSignatureWithoutIDsIsTheAuthorLineAlone(t *testing.T) {
	taskID := "1b9d6bcd-bbfd-4b2d-9b5d-ab8dfbbd4bed"
	runID := "3f2a7c10-9e4d-4b8a-8f21-1c5d6e7f8a90"
	chatID := "9c8b7a65-4321-4fed-8cba-9876543210fe"
	for _, sig := range []string{
		TaskRunSignature(taskID, runID, false),
		ChatSignature(chatID, false),
	} {
		if !strings.Contains(sig, SignatureAuthor) {
			t.Fatalf("the signature lost the author line:\n%s", sig)
		}
		for _, unwanted := range []string{"Task:", "Run:", "Chat:", taskID, runID, chatID} {
			if strings.Contains(sig, unwanted) {
				t.Fatalf("a signature without ids has %q:\n%s", unwanted, sig)
			}
		}
	}
}

// The setting reaches both agents prompts, so a pull request either names its task, run or
// chat or ends its signature with the author line alone.
func TestAgentPromptSignatureFollowsTheSetting(t *testing.T) {
	taskID := "1b9d6bcd-bbfd-4b2d-9b5d-ab8dfbbd4bed"
	runID := "3f2a7c10-9e4d-4b8a-8f21-1c5d6e7f8a90"
	chatID := "9c8b7a65-4321-4fed-8cba-9876543210fe"
	taskPrompt := func(ids bool) string {
		return NewTaskAgent(
			taskID, runID, "gpt-test", nil, "Do the thing", settings.LLMConfig{}, 0,
			nil, promptTestProvider{}, nil, false, "https://github.com", "https://api.github.com",
			nil, nil, nil, nil, nil, nil, ids,
		).SystemPrompt
	}
	chatPrompt := func(ids bool) string {
		return NewChatAgent(
			chatID, nil, nil, "gpt-test", ChatAgentConfig{}, nil, promptTestProvider{},
			nil, nil, nil, "https://github.com", "https://api.github.com", nil, nil, ids,
		).SystemPrompt
	}

	for _, prompt := range []string{taskPrompt(true), chatPrompt(true)} {
		if !strings.Contains(prompt, "the 5-character link text") {
			t.Fatalf("a prompt with ids does not say how to copy them:\n%s", prompt)
		}
	}
	for _, prompt := range []string{taskPrompt(false), chatPrompt(false)} {
		if !strings.Contains(prompt, "\n"+SignatureAuthor+"\n\n"+signatureOnlyRule) {
			t.Fatalf("a prompt without ids does not have the author line alone:\n%s", prompt)
		}
		if strings.Contains(prompt, "the 5-character link text") {
			t.Fatalf("a prompt without ids asks for link text:\n%s", prompt)
		}
		for _, unwanted := range []string{taskID, runID, chatID} {
			if strings.Contains(prompt, unwanted) {
				t.Fatalf("a prompt without ids carries %q:\n%s", unwanted, prompt)
			}
		}
	}
}
