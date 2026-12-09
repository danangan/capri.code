package evals

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/danangrahma/capri-backend-go/internal/capri/core"
)

func TestGoldensHaveFixtures(t *testing.T) {
	goldens, err := LoadGoldens()
	if err != nil {
		t.Fatal(err)
	}
	if len(goldens) == 0 {
		t.Fatal("no goldens")
	}
	for _, golden := range goldens {
		if _, err := os.Stat(filepath.Join(FixturesDir, golden.Fixture())); err != nil {
			t.Errorf("golden %q: %v", golden.Input, err)
		}
	}
}

func TestRenderStepsFits(t *testing.T) {
	var messages []core.ChatMessage
	for range 40 {
		messages = append(messages,
			core.ChatMessage{Role: "assistant", Content: "Reading", ToolCalls: []core.ToolCall{{ID: "1", Name: "run_command"}}},
			core.ChatMessage{Role: "tool", Name: "run_command", Content: strings.Repeat("x", 5000)},
		)
	}
	rendered := RenderSteps(messages, 6000)
	if len(rendered) > 6000 {
		t.Fatalf("%d chars", len(rendered))
	}
	if !strings.Contains(rendered, "steps omitted") || !strings.Contains(rendered, "chars truncated") {
		t.Fatal(rendered)
	}
	if got := RenderSteps(messages[:2], 1_000_000); strings.Contains(got, "omitted") {
		t.Fatal(got)
	}
}

func TestLastReply(t *testing.T) {
	messages := []core.ChatMessage{
		{Role: "assistant", Content: "Done, see the PR."},
		{Role: "tool", Content: "ok"},
		{Role: "assistant", Content: " "},
	}
	if got := LastReply(messages); got != "Done, see the PR." {
		t.Fatal(got)
	}
}

func TestLoadSettings(t *testing.T) {
	EnvFile = filepath.Join(t.TempDir(), ".test.env")
	t.Setenv("X_LLM_MODEL", "from-env")
	err := os.WriteFile(EnvFile, []byte("# judge\nexport X_LLM_MODEL=from-file\nX_API_KEY='key'\nX_API_BASE_URL=http://llm\nX_CONTEXT_WINDOW=1000\n"), 0o600)
	if err != nil {
		t.Fatal(err)
	}
	s, err := LoadSettings("X_", "openai", "anthropic")
	if err != nil {
		t.Fatal(err)
	}
	if s.Provider != "openai" || s.Model != "from-env" || s.APIKey != "key" || s.ContextWindow != 1000 {
		t.Fatalf("%+v", s)
	}
	t.Setenv("X_LLM_PROVIDER", "other")
	if _, err := LoadSettings("X_", "openai"); err == nil {
		t.Fatal("accepted an unknown provider")
	}
}

func TestPullRequestCheck(t *testing.T) {
	for outcome, want := range map[PullRequestOutcome]bool{
		{}:                                     false,
		{URL: "http://pr", TestsPassed: false}: false,
		{URL: "http://pr", TestsPassed: true}:  true,
	} {
		result, err := PullRequestCheck{outcome}.Measure(context.Background(), nil)
		if err != nil || result.Success != want {
			t.Errorf("%+v: %+v %v", outcome, result, err)
		}
	}
}

func TestJSONObject(t *testing.T) {
	if got := jsonObject("Sure:\n```json\n{\"score\": 8}\n```"); got != `{"score": 8}` {
		t.Fatal(got)
	}
}
