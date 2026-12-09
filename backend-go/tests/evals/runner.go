package evals

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"testing"

	"github.com/danangrahma/capri-backend-go/internal/capri/core"
	"github.com/jackdanger/deepeval-go/models"
	"github.com/jackdanger/deepeval-go/testcase"
)

// Golden is a task on a fixture repo, from DatasetPath.
type Golden struct {
	Input              string         `json:"input"`
	ExpectedOutput     string         `json:"expected_output"`
	AdditionalMetadata map[string]any `json:"additional_metadata"`
}

func (g Golden) Fixture() string {
	fixture, _ := g.AdditionalMetadata["fixture"].(string)
	return fixture
}

func LoadGoldens() ([]Golden, error) {
	data, err := os.ReadFile(DatasetPath)
	if err != nil {
		return nil, err
	}
	var goldens []Golden
	if err := json.Unmarshal(data, &goldens); err != nil {
		return nil, fmt.Errorf("%s: %w", DatasetPath, err)
	}
	for i, golden := range goldens {
		if golden.Fixture() == "" {
			return nil, fmt.Errorf("golden %d has no additional_metadata.fixture", i)
		}
	}
	return goldens, nil
}

// RunAgent takes the repo and the instruction, and returns the agent's messages.
type RunAgent func(ctx context.Context, repo, instruction string) ([]core.ChatMessage, error)

func NewID() string {
	b := make([]byte, 16)
	_, _ = rand.Read(b)
	return hex.EncodeToString(b)
}

// Evaluate seeds a fresh copy of the golden's fixture repo, asks the agent for a pull
// request, and grades the result.
func Evaluate(t *testing.T, golden Golden, gitea *Gitea, judge models.LLM, judgeSettings LLMSettings, run RunAgent) {
	t.Helper()
	ctx := t.Context()
	fixture := golden.Fixture()
	repo, err := SeedRepo(gitea, filepath.Join(FixturesDir, fixture), fixture+"-"+NewID()[:8])
	if err != nil {
		t.Fatal(err)
	}

	// The metrics grade the pull request, which agents only open when asked
	messages, err := run(ctx, repo, golden.Input+"\n\nOpen a pull request with the change.")
	finalMessage := LastReply(messages)
	if err != nil {
		// Scored as a failure instead of erroring the test
		finalMessage = fmt.Sprintf("Agent failed: %v", err)
	}
	outcome, err := InspectPullRequest(gitea, repo)
	if err != nil {
		t.Fatal(err)
	}

	maxChars := judgeSettings.MaxInputChars()
	steps := RenderSteps(messages, maxChars/2)
	if dir := os.Getenv("EVAL_TRACE_DIR"); dir != "" {
		if err := os.MkdirAll(dir, 0o755); err == nil {
			_ = os.WriteFile(filepath.Join(dir, NewID()[:8]+".json"), []byte(steps), 0o644)
		}
	}
	tc := &testcase.LLMTestCase{
		Input:          golden.Input,
		ActualOutput:   outcome.Render(finalMessage, maxChars/2),
		ExpectedOutput: golden.ExpectedOutput,
	}
	for _, metric := range Metrics(judge, steps, outcome) {
		result, err := metric.Measure(ctx, tc)
		switch {
		case err != nil:
			t.Errorf("%s errored: %v", metric.Name(), err)
		case !result.Success:
			t.Errorf("%s failed: score %.2f: %s", metric.Name(), result.Score, result.Reason)
		default:
			t.Logf("%s passed: score %.2f: %s", metric.Name(), result.Score, result.Reason)
		}
	}
}
