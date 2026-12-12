package tasks

import (
	"context"
	"encoding/json"
	"fmt"
	"strings"
	"time"

	"github.com/danangan/capri/backend-go/pkg/llm"
)

// RunContextTools are the agent's tools for its own run and the task's earlier ones:
// get_current_run, get_previous_runs and get_run_detail. They read the runs table only,
// so they need no sandbox, and a task run gets them while a chat doesn't, since a chat
// has no run.
type RunContextTools struct {
	TaskService *TaskService
	// The run the agent is doing
	RunID string
	// The most runs get_previous_runs names at once, so a task with many runs can't fill
	// the context window
	MaxRuns int
}

// DefaultMaxRunContextRuns is how many earlier runs get_previous_runs lists without one,
// and MaxRunContextRuns is the most one call lists, so a task with many runs can't fill
// the context window.
const (
	DefaultMaxRunContextRuns = 10
	MaxRunContextRuns        = 50
)

func (t *RunContextTools) CurrentDefinition() llm.Tool {
	return llm.Tool{
		Type: "function",
		Function: llm.ToolFunction{
			Name:        "get_current_run",
			Description: "Get this run: its ID, its task's ID, its status, when it started and how long it has been running. An earlier run may have changed things, so check get_previous_runs before repeating work.",
			Parameters:  map[string]any{"type": "object", "properties": map[string]any{}},
		},
	}
}

func (t *RunContextTools) PreviousDefinition() llm.Tool {
	return llm.Tool{
		Type: "function",
		Function: llm.ToolFunction{
			Name:        "get_previous_runs",
			Description: "List this task's earlier runs, newest first, without this one: each ID, status, and when it started and finished. Use get_run_detail for what one of them resulted in.",
			Parameters: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"limit": map[string]any{
						"type": "integer", "default": DefaultMaxRunContextRuns,
						"description": "How many to list, up to " + itoa(MaxRunContextRuns),
					},
					"status": map[string]any{
						"type": "string", "description": "Only runs with this status",
						"enum": []string{
							string(RunRunning), string(RunSuccess), string(RunFailed),
							string(RunCancelling), string(RunCancelled), string(RunInterrupted),
						},
					},
				},
				"required": []string{},
			},
		},
	}
}

func (t *RunContextTools) DetailDefinition() llm.Tool {
	return llm.Tool{
		Type: "function",
		Function: llm.ToolFunction{
			Name:        "get_run_detail",
			Description: "Get one of this task's runs, from get_previous_runs: when it started and finished, its status, the tokens it used, and its final result. A result can be out of date, so check the repository before you rely on it.",
			Parameters: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"id": map[string]any{"type": "string", "description": "The run's ID, from get_previous_runs"},
				},
				"required": []string{"id"},
			},
		},
	}
}

// Current describes this run.
func (t *RunContextTools) Current() (string, error) {
	run, err := t.TaskService.GetRunRow(context.Background(), t.RunID)
	if err != nil {
		return "", err
	}
	if run == nil {
		return "", fmt.Errorf("this run isn't in the database")
	}
	detail := map[string]any{
		"run_id": run.ID, "task_id": run.TaskID, "status": run.Status,
		"started_at": run.StartedAt, "elapsed": elapsed(run.StartedAt, nil),
	}
	if run.FinishedAt != nil {
		detail["finished_at"] = *run.FinishedAt
		detail["elapsed"] = elapsed(run.StartedAt, run.FinishedAt)
	}
	return toJSON(detail)
}

// Previous lists this task's earlier runs, newest first, without this one.
func (t *RunContextTools) Previous(limit int, status string) (string, error) {
	run, err := t.TaskService.GetRunRow(context.Background(), t.RunID)
	if err != nil {
		return "", err
	}
	if run == nil {
		return "", fmt.Errorf("this run isn't in the database")
	}
	limit = t.limit(limit)
	var filter *RunStatus
	if status != "" {
		value := RunStatus(status)
		if !knownStatus(value) {
			return "", fmt.Errorf("there's no status called %q", status)
		}
		filter = &value
	}
	runs, err := t.TaskService.ListEarlierRuns(context.Background(), run.TaskID, run.ID, limit, filter)
	if err != nil {
		return "", err
	}
	if len(runs) == 0 {
		if filter == nil {
			return "This is the task's first run, so it has no earlier ones.", nil
		}
		return fmt.Sprintf("This task has no earlier run with the status %q.", status), nil
	}
	lines := make([]string, 0, len(runs))
	for _, earlier := range runs {
		lines = append(lines, "- "+earlier.ID+": "+string(earlier.Status)+
			", started "+earlier.StartedAt+", took "+elapsed(earlier.StartedAt, earlier.FinishedAt))
	}
	return fmt.Sprintf("Earlier runs of this task, newest first (%d):\n%s", len(runs), strings.Join(lines, "\n")), nil
}

// Detail describes one of this task's runs, and refuses another task's.
func (t *RunContextTools) Detail(runID string) (string, error) {
	current, err := t.TaskService.GetRunRow(context.Background(), t.RunID)
	if err != nil {
		return "", err
	}
	if current == nil {
		return "", fmt.Errorf("this run isn't in the database")
	}
	run, err := t.TaskService.GetRunRow(context.Background(), runID)
	if err != nil {
		return "", err
	}
	if run == nil {
		return "", fmt.Errorf("there's no run with the ID %q", runID)
	}
	if run.TaskID != current.TaskID {
		return "", fmt.Errorf("run %s isn't this task's, so you can't read it. Use get_previous_runs for this task's runs", runID)
	}
	detail := map[string]any{
		"run_id": run.ID, "task_id": run.TaskID, "status": run.Status,
		"started_at": run.StartedAt, "elapsed": elapsed(run.StartedAt, run.FinishedAt),
		"input_tokens": run.InputTokens, "output_tokens": run.OutputTokens,
	}
	if run.FinishedAt != nil {
		detail["finished_at"] = *run.FinishedAt
	}
	if run.Result != nil {
		detail["result"] = *run.Result
	}
	return toJSON(detail)
}

// limit is how many runs to list: DefaultMaxRunContextRuns without one, and never more
// than MaxRunContextRuns, whatever the agent asks for.
func (t *RunContextTools) limit(limit int) int {
	most := t.MaxRuns
	if most <= 0 || most > MaxRunContextRuns {
		most = MaxRunContextRuns
	}
	if limit <= 0 {
		return DefaultMaxRunContextRuns
	}
	return min(limit, most)
}

func knownStatus(status RunStatus) bool {
	for _, candidate := range []RunStatus{
		RunPending, RunRunning, RunInterrupted, RunSuccess, RunFailed, RunCancelling, RunCancelled,
	} {
		if candidate == status {
			return true
		}
	}
	return false
}

// elapsed says how long a run took, or has been going. A run without a finish time is
// still going.
func elapsed(startedAt string, finishedAt *string) string {
	start, err := time.Parse(time.RFC3339, startedAt)
	if err != nil {
		return "unknown"
	}
	end := time.Now()
	if finishedAt != nil {
		parsed, err := time.Parse(time.RFC3339, *finishedAt)
		if err != nil {
			return "unknown"
		}
		end = parsed
	}
	seconds := int(end.Sub(start).Seconds())
	switch {
	case seconds < 0:
		return "unknown"
	case seconds < 60:
		return fmt.Sprintf("%ds", seconds)
	case seconds < 60*60:
		return fmt.Sprintf("%dm", seconds/60)
	default:
		return fmt.Sprintf("%dh%dm", seconds/(60*60), (seconds/60)%60)
	}
}

func toJSON(value any) (string, error) {
	data, err := json.Marshal(value)
	if err != nil {
		return "", err
	}
	return string(data), nil
}
