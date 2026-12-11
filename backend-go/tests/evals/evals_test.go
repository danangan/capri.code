//go:build evals

package evals

import (
	"context"
	"fmt"
	"os"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/agent/tools"
	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/sandbox"
	"github.com/danangan/capri/backend-go/pkg/settings"
)

var (
	gitea         *Gitea
	judge         *Judge
	judgeSettings LLMSettings
	goldens       []Golden
)

func TestMain(m *testing.M) {
	os.Exit(run(m))
}

func run(m *testing.M) int {
	var err error
	if judgeSettings, err = LoadSettings("EVAL_JUDGE_", "openai", "anthropic"); err != nil {
		fmt.Fprintln(os.Stderr, err)
		return 1
	}
	judge = NewJudge(judgeSettings)
	if goldens, err = LoadGoldens(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		return 1
	}
	if gitea, err = StartGitea(context.Background()); err != nil {
		fmt.Fprintln(os.Stderr, err)
		return 1
	}
	defer gitea.Stop()
	return m.Run()
}

// forEachGolden runs each golden as a subtest named after its fixture.
func forEachGolden(t *testing.T, run RunAgent) {
	for i, golden := range goldens {
		t.Run(fmt.Sprintf("%s-%d", golden.Fixture(), i), func(t *testing.T) {
			Evaluate(t, golden, gitea, judge, judgeSettings, run)
		})
	}
}

// Always isolated in a Lima VM, whatever the app's sandbox setting.
func limaProvider(t *testing.T) *sandbox.LimaSandboxProvider {
	provider, err := sandbox.NewLimaSandboxProvider()
	if err != nil {
		t.Fatal(err)
	}
	return provider
}

func TestTaskAgent(t *testing.T) {
	agentSettings, err := LoadSettings("TASK_AGENT_", "openai")
	if err != nil {
		t.Fatal(err)
	}
	forEachGolden(t, func(ctx context.Context, repo, instruction string) ([]llm.ChatMessage, error) {
		llmConfig := settings.LLMConfig{APIURL: agentSettings.BaseURL, APIKey: agentSettings.APIKey}
		model := llm.NewOpenAIChat(llmConfig.APIURL, llmConfig.APIKey, agentSettings.Model)
		taskAgent := agent.NewTaskAgent(
			NewID(), NewID(), agentSettings.Model, []string{repo}, instruction, llmConfig, agentSettings.ContextWindow,
			GiteaHelper{gitea}, limaProvider(t), nil, false, gitea.LimaURL(), gitea.APIURL(),
			nil, nil, nil, tools.CreateTools(model, agentSettings.ContextWindow, nil, nil, nil), nil, nil,
			true,
		)
		_, err := taskAgent.Start(ctx, func() bool { return false }, func([]llm.ChatMessage) {}, func(map[string]any) {})
		return taskAgent.Messages, err
	})
}

func TestChatAgent(t *testing.T) {
	agentSettings, err := LoadSettings("CHAT_AGENT_", "openai")
	if err != nil {
		t.Fatal(err)
	}
	forEachGolden(t, func(ctx context.Context, repo, instruction string) ([]llm.ChatMessage, error) {
		model := llm.NewOpenAIChat(agentSettings.BaseURL, agentSettings.APIKey, agentSettings.Model)
		baseBranch := BaseBranch
		chatAgent := agent.NewChatAgent(
			NewID(), []string{repo}, &baseBranch, agentSettings.Model,
			agent.ChatAgentConfig{
				ContextWindow: agentSettings.ContextWindow,
				APIURL:        agentSettings.BaseURL, APIKey: agentSettings.APIKey,
			},
			GiteaHelper{gitea}, limaProvider(t),
			tools.CreateTools(model, agentSettings.ContextWindow, nil, nil, nil), nil, nil,
			gitea.LimaURL(), gitea.APIURL(), nil, nil, true,
		)
		defer chatAgent.Close()
		return chatAgent.Reply(ctx, []llm.ChatMessage{{Role: "user", Content: instruction}},
			func(string) {}, func(string) {}, func([]llm.ChatMessage) {})
	})
}
