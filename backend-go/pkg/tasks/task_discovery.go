package tasks

import (
	"context"
	"fmt"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/llm"
)

// TaskDiscoveryTools let an agent discover the workspace's tasks, their runs, and logs.
// They read only, so a task run and a chat both get them. Results can be out of date.
type TaskDiscoveryTools struct {
	TaskService *TaskService
	// MaxTasks limits how many tasks a single list call returns.
	MaxTasks int
	// MaxRuns limits how many runs a single list call returns.
	MaxRuns int
	// MaxLogLines limits how many log entries a single call returns.
	MaxLogLines int
}

const (
	DefaultMaxDiscoveredTasks = 20
	MaxDiscoveredTasks        = 50
	DefaultMaxDiscoveredRuns  = 20
	MaxDiscoveredRuns         = 50
	DefaultMaxDiscoveredLogs  = 50
	MaxDiscoveredLogs         = 100
)

func (t *TaskDiscoveryTools) ListTasksDefinition() llm.Tool {
	return llm.Tool{
		Type: "function",
		Function: llm.ToolFunction{
			Name:        "list_tasks",
			Description: "List other tasks in this workspace, newest first. Use it to discover what tasks exist, then list_task_runs/get_task_run to inspect them. Returns each task's id, title, status, schedule, repo(s) and whether it is pinned.",
			Parameters: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"search": map[string]any{"type": "string", "description": "Only tasks whose title, instruction, or repo contains this text"},
					"status": map[string]any{
						"type": "string", "description": "Only tasks with this status",
						"enum": []string{
							string(TaskScheduled), string(TaskPending), string(TaskRunning), string(TaskSuccess),
							string(TaskFailed), string(TaskCancelling), string(TaskCancelled), string(TaskInterrupted),
						},
					},
					"scheduled": map[string]any{"type": "boolean", "description": "Only scheduled tasks when true, or only one-time tasks when false"},
					"limit":     map[string]any{"type": "integer", "default": DefaultMaxDiscoveredTasks, "description": "How many to list, up to " + itoa(MaxDiscoveredTasks)},
					"offset":    map[string]any{"type": "integer", "default": 0, "description": "How many to skip"},
				},
				"required": []string{},
			},
		},
	}
}

func (t *TaskDiscoveryTools) GetTaskDefinition() llm.Tool {
	return llm.Tool{
		Type: "function",
		Function: llm.ToolFunction{
			Name:        "get_task",
			Description: "Get one task by ID (from list_tasks): its instruction, schedule, repo(s), model, status, and timestamps.",
			Parameters: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"task_id": map[string]any{"type": "string", "description": "The task's ID, from list_tasks"},
				},
				"required": []string{"task_id"},
			},
		},
	}
}

func (t *TaskDiscoveryTools) ListTaskRunsDefinition() llm.Tool {
	return llm.Tool{
		Type: "function",
		Function: llm.ToolFunction{
			Name:        "list_task_runs",
			Description: "List runs for a task, newest first by default. Use it to see a task's run history, then get_task_run for the result or get_task_run_logs for its logs.",
			Parameters: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"task_id": map[string]any{"type": "string", "description": "The task's ID, from list_tasks"},
					"limit":   map[string]any{"type": "integer", "default": DefaultMaxDiscoveredRuns, "description": "How many to list, up to " + itoa(MaxDiscoveredRuns)},
					"offset":  map[string]any{"type": "integer", "default": 0, "description": "How many to skip"},
					"status": map[string]any{
						"type": "string", "description": "Only runs with this status",
						"enum": []string{
							string(RunRunning), string(RunSuccess), string(RunFailed),
							string(RunCancelling), string(RunCancelled), string(RunInterrupted),
						},
					},
					"order": map[string]any{"type": "string", "description": "Sort by start time: desc (newest first, default) or asc", "enum": []string{"desc", "asc"}},
				},
				"required": []string{"task_id"},
			},
		},
	}
}

func (t *TaskDiscoveryTools) GetTaskRunDefinition() llm.Tool {
	return llm.Tool{
		Type: "function",
		Function: llm.ToolFunction{
			Name:        "get_task_run",
			Description: "Get one run by ID: its task, status, times, token usage, and final result. The result can be out of date, so check the repository before relying on it.",
			Parameters: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"run_id": map[string]any{"type": "string", "description": "The run's ID, from list_task_runs"},
				},
				"required": []string{"run_id"},
			},
		},
	}
}

func (t *TaskDiscoveryTools) SearchTaskRunLogsDefinition() llm.Tool {
	return llm.Tool{
		Type: "function",
		Function: llm.ToolFunction{
			Name:        "search_task_run_logs",
			Description: "Search one run's logs for text (case-insensitive) and return the matching entries. Use it to find an error or a line in a long run without paging through the whole log. Results are capped.",
			Parameters: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"run_id": map[string]any{"type": "string", "description": "The run's ID, from list_task_runs"},
					"text":   map[string]any{"type": "string", "description": "The text to find (matched case-insensitively)"},
					"limit":  map[string]any{"type": "integer", "default": DefaultMaxDiscoveredLogs, "description": "How many matching entries to return, up to " + itoa(MaxDiscoveredLogs)},
					"offset": map[string]any{"type": "integer", "default": 0, "description": "How many matches to skip"},
				},
				"required": []string{"run_id", "text"},
			},
		},
	}
}

func (t *TaskDiscoveryTools) GetTaskRunLogsDefinition() llm.Tool {
	return llm.Tool{
		Type: "function",
		Function: llm.ToolFunction{
			Name:        "get_task_run_logs",
			Description: "Get a page of a run's logs (the agent's messages/tool output) in order. Use it to inspect what a run did. Logs may be large; use limit/offset to page through them.",
			Parameters: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"run_id": map[string]any{"type": "string", "description": "The run's ID, from list_task_runs"},
					"limit":  map[string]any{"type": "integer", "default": DefaultMaxDiscoveredLogs, "description": "How many log entries to return, up to " + itoa(MaxDiscoveredLogs)},
					"offset": map[string]any{"type": "integer", "default": 0, "description": "How many to skip"},
					"order":  map[string]any{"type": "string", "description": "Log order: asc (oldest first, default) or desc", "enum": []string{"asc", "desc"}},
				},
				"required": []string{"run_id"},
			},
		},
	}
}

func (t *TaskDiscoveryTools) ListTasks(ctx context.Context, search string, status string, scheduled *bool, limit, offset int) (string, error) {
	limit = clamp(limit, DefaultMaxDiscoveredTasks, t.MaxTasks, MaxDiscoveredTasks)
	if offset < 0 {
		offset = 0
	}
	var statuses []TaskStatus
	if status != "" {
		value := TaskStatus(status)
		if !validTaskStatus(value) {
			return "", fmt.Errorf("there's no task status called %q", status)
		}
		statuses = []TaskStatus{value}
	}
	page, err := t.TaskService.ListTasks(ctx, limit, offset, search, statuses, scheduled, nil)
	if err != nil {
		return "", err
	}
	if len(page.Items) == 0 {
		return "No tasks found.", nil
	}
	lines := make([]string, 0, len(page.Items))
	for _, task := range page.Items {
		id := ""
		if task.ID != nil {
			id = *task.ID
		}
		title := "(no title)"
		if task.Title != nil && *task.Title != "" {
			title = *task.Title
		}
		st := ""
		if task.Status != nil {
			st = string(*task.Status)
		}
		repo := ""
		if len(task.Repos) > 0 {
			repo = strings.Join(task.Repos, ", ")
		} else if task.Repo != nil {
			repo = *task.Repo
		}
		sched := "one-time"
		if task.Schedule != nil && *task.Schedule != "" {
			sched = "schedule: " + *task.Schedule
			if task.Timezone != nil && *task.Timezone != "" {
				sched += " (" + *task.Timezone + ")"
			}
			if task.Disabled != nil && *task.Disabled {
				sched += ", disabled"
			}
		}
		lines = append(lines, fmt.Sprintf("- %s | %s | status=%s | %s | repos=%s", id, title, st, sched, repo))
	}
	return fmt.Sprintf("Tasks (%d of %d total, offset %d):\n%s", len(page.Items), page.Total, offset, strings.Join(lines, "\n")), nil
}

func (t *TaskDiscoveryTools) GetTask(ctx context.Context, taskID string) (string, error) {
	task, err := t.TaskService.GetTask(ctx, taskID)
	if err != nil {
		return "", err
	}
	// Avoid returning overly large/noisy internals; TaskWithStatus is already the API shape.
	return toJSON(task)
}

func (t *TaskDiscoveryTools) ListTaskRuns(ctx context.Context, taskID string, limit, offset int, status string, order string) (string, error) {
	limit = clamp(limit, DefaultMaxDiscoveredRuns, t.MaxRuns, MaxDiscoveredRuns)
	if offset < 0 {
		offset = 0
	}
	if order == "" {
		order = "desc"
	}
	if order != "asc" && order != "desc" {
		return "", fmt.Errorf("order must be asc or desc")
	}
	var filter *RunStatus
	if status != "" {
		v := RunStatus(status)
		if !knownStatus(v) {
			return "", fmt.Errorf("there's no run status called %q", status)
		}
		filter = &v
	}
	page, err := t.TaskService.ListRuns(ctx, taskID, limit, offset, filter, order)
	if err != nil {
		return "", err
	}
	if len(page.Items) == 0 {
		return fmt.Sprintf("No runs found for task %s.", taskID), nil
	}
	lines := make([]string, 0, len(page.Items))
	for _, run := range page.Items {
		line := fmt.Sprintf("- %s | %s | started %s | took %s", run.ID, run.Status, run.StartedAt, elapsed(run.StartedAt, run.FinishedAt))
		if run.PRURL != nil && *run.PRURL != "" {
			line += " | pr=" + *run.PRURL
		}
		lines = append(lines, line)
	}
	return fmt.Sprintf("Runs for task %s (%d of %d total, offset %d, order %s):\n%s", taskID, len(page.Items), page.Total, offset, order, strings.Join(lines, "\n")), nil
}

func (t *TaskDiscoveryTools) GetTaskRun(ctx context.Context, runID string) (string, error) {
	run, err := t.TaskService.GetRunRow(ctx, runID)
	if err != nil {
		return "", err
	}
	if run == nil {
		return "", fmt.Errorf("there's no run with the ID %q", runID)
	}
	detail := map[string]any{
		"run_id": run.ID, "task_id": run.TaskID, "status": run.Status,
		"started_at": run.StartedAt, "elapsed": elapsed(run.StartedAt, run.FinishedAt),
		"input_tokens": run.InputTokens, "output_tokens": run.OutputTokens,
	}
	if run.Model != nil {
		detail["model"] = *run.Model
	}
	if run.FinishedAt != nil {
		detail["finished_at"] = *run.FinishedAt
	}
	if run.Result != nil {
		detail["result"] = *run.Result
	}
	return toJSON(detail)
}

func (t *TaskDiscoveryTools) SearchTaskRunLogs(ctx context.Context, runID string, text string, limit, offset int) (string, error) {
	limit = clamp(limit, DefaultMaxDiscoveredLogs, t.MaxLogLines, MaxDiscoveredLogs)
	if offset < 0 {
		offset = 0
	}
	text = strings.TrimSpace(text)
	if text == "" {
		return "", fmt.Errorf("give the text to search for")
	}
	page, err := t.TaskService.SearchRunLogs(ctx, runID, text, limit, offset)
	if err != nil {
		return "", err
	}
	out := map[string]any{
		"run":     page.Run,
		"logs":    page.Items,
		"total":   page.Total,
		"limit":   limit,
		"offset":  offset,
		"matched": len(page.Items),
		"query":   text,
	}
	return toJSON(out)
}

func (t *TaskDiscoveryTools) GetTaskRunLogs(ctx context.Context, runID string, limit, offset int, order string) (string, error) {
	limit = clamp(limit, DefaultMaxDiscoveredLogs, t.MaxLogLines, MaxDiscoveredLogs)
	if offset < 0 {
		offset = 0
	}
	if order == "" {
		order = "asc"
	}
	if order != "asc" && order != "desc" {
		return "", fmt.Errorf("order must be asc or desc")
	}
	page, err := t.TaskService.GetRunLogs(ctx, runID, limit, offset, order, "")
	if err != nil {
		return "", err
	}
	// Return as JSON so the agent can read structured logs; keep it bounded by limit.
	out := map[string]any{
		"run":    page.Run,
		"logs":   page.Items,
		"total":  page.Total,
		"limit":  limit,
		"offset": offset,
		"order":  order,
	}
	return toJSON(out)
}

func clamp(value, def, configuredMax, hardMax int) int {
	max := configuredMax
	if max <= 0 || max > hardMax {
		max = hardMax
	}
	if value <= 0 {
		return def
	}
	if value > max {
		return max
	}
	return value
}

func validTaskStatus(status TaskStatus) bool {
	switch status {
	case TaskScheduled, TaskPending, TaskRunning, TaskSuccess, TaskFailed, TaskCancelling, TaskCancelled, TaskInterrupted:
		return true
	}
	return false
}
