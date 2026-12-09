package evals

import (
	"context"

	"github.com/jackdanger/deepeval-go/metrics"
	"github.com/jackdanger/deepeval-go/metrics/agentic"
	"github.com/jackdanger/deepeval-go/metrics/geval"
	"github.com/jackdanger/deepeval-go/models"
	"github.com/jackdanger/deepeval-go/testcase"
)

// Metrics grade a run: the LLM judges, then a deterministic check of the pull request.
// `steps` is the run's rendered trace, which the trace metrics judge with the outcome.
func Metrics(judge models.LLM, steps string, outcome PullRequestOutcome) []metrics.Metric {
	taskCompletion := agentic.NewTaskCompletion(judge)
	taskCompletion.Threshold = 0.7

	stepEfficiency := geval.New("", []testcase.Param{testcase.ParamInput, testcase.ParamActualOutput}, judge)
	stepEfficiency.Threshold = 0.5
	stepEfficiency.EvaluationSteps = []string{
		"Read the agent's steps in the actual output: its messages, tool calls and their results.",
		"Penalize redundant steps, such as reading the same file or running the same command again for no reason, and detours unrelated to the task.",
		"Penalize failed steps that were retried without changing the approach.",
		"Don't penalize steps the task needed, such as reading the code before changing it, running the tests, and opening the pull request.",
	}

	correctness := geval.New("", []testcase.Param{
		testcase.ParamInput, testcase.ParamActualOutput, testcase.ParamExpectedOutput,
	}, judge)
	correctness.Threshold = 0.7
	correctness.EvaluationSteps = []string{
		"If no pull request was opened, the score is 0.",
		"Check that the pull request diff implements every part of the task in the input.",
		"Compare the diff with the expected output: equivalent changes in a different style are fine; missing or contradicting behavior is not.",
		"Penalize changes unrelated to the task, broken or removed existing behavior, and failing repository tests.",
		"Reward tests added for the new behavior when the expected output asks for them.",
	}

	return []metrics.Metric{
		withSteps{named{taskCompletion, "Task Completion"}, steps},
		withSteps{named{stepEfficiency, "Step Efficiency"}, steps},
		named{correctness, "Correctness"},
		PullRequestCheck{outcome},
	}
}

// named renames a metric, since every GEval is called "GEval".
type named struct {
	metrics.Metric
	name string
}

func (n named) Name() string { return n.name }

// withSteps judges the agent's steps followed by the outcome, instead of the outcome only.
type withSteps struct {
	metrics.Metric
	steps string
}

func (w withSteps) Measure(ctx context.Context, tc *testcase.LLMTestCase) (metrics.Result, error) {
	traced := *tc
	traced.ActualOutput = "Agent's steps:\n" + w.steps + "\n\n" + tc.ActualOutput
	return w.Metric.Measure(ctx, &traced)
}

// PullRequestCheck is deterministic: a pull request was opened and the repo's tests pass
// on its branch.
type PullRequestCheck struct {
	Outcome PullRequestOutcome
}

func (PullRequestCheck) Name() string { return "PR Opened & Tests Pass" }

func (PullRequestCheck) RequiredParams() []testcase.Param { return nil }

func (c PullRequestCheck) Measure(context.Context, *testcase.LLMTestCase) (metrics.Result, error) {
	switch {
	case c.Outcome.URL == "":
		return metrics.Result{Score: 0, Reason: "No pull request was opened."}, nil
	case !c.Outcome.TestsPassed:
		return metrics.Result{Score: 0, Reason: "Tests fail on the PR branch:\n" + c.Outcome.TestOutput}, nil
	default:
		return metrics.Result{Score: 1, Success: true, Reason: "PR opened and tests pass."}, nil
	}
}
