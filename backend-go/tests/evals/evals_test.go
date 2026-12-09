//go:build evals

package evals

import (
	"context"
	"fmt"
	"os"
	"testing"

	"github.com/danangrahma/capri-backend-go/internal/capri/core"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/agent"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/agent/tools"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/sandbox"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/settings"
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
	forEachGolden(t, func(ctx context.Context, repo, instruction string) ([]core.ChatMessage, error) {
		llm := settings.LLMConfig{APIURL: agentSettings.BaseURL, APIKey: agentSettings.APIKey}
		model := core.NewOpenAIChat(llm.APIURL, llm.APIKey, agentSettings.Model)
		taskAgent := agent.NewTaskAgent(
			NewID(), agentSettings.Model, []string{repo}, instruction, llm, agentSettings.ContextWindow,
			GiteaHelper{gitea}, limaProvider(t), nil, false, gitea.LimaURL(), gitea.APIURL(),
			nil, nil, nil, tools.CreateTools(model, agentSettings.ContextWindow, nil, nil),
		)
		_, err := taskAgent.Start(ctx, func() bool { return false }, func([]core.ChatMessage) {}, func(map[string]any) {})
		return taskAgent.Messages, err
	})
}

func TestChatAgent(t *testing.T) {
	agentSettings, err := LoadSettings("CHAT_AGENT_", "openai")
	if err != nil {
		t.Fatal(err)
	}
	forEachGolden(t, func(ctx context.Context, repo, instruction string) ([]core.ChatMessage, error) {
		model := core.NewOpenAIChat(agentSettings.BaseURL, agentSettings.APIKey, agentSettings.Model)
		baseBranch := BaseBranch
		chatAgent := agent.NewChatAgent(
			NewID(), []string{repo}, &baseBranch, agentSettings.Model,
			agent.ChatAgentConfig{
				ContextWindow: agentSettings.ContextWindow,
				APIURL:        agentSettings.BaseURL, APIKey: agentSettings.APIKey,
			},
			GiteaHelper{gitea}, limaProvider(t),
			tools.CreateTools(model, agentSettings.ContextWindow, nil, nil), nil, nil,
			gitea.LimaURL(), gitea.APIURL(),
		)
		defer chatAgent.Close()
		return chatAgent.Reply(ctx, []core.ChatMessage{{Role: "user", Content: instruction}},
			func(string) {}, func(string) {}, func([]core.ChatMessage) {})
	})
}
