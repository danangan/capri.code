// Package tasks stores tasks, their runs and schedules.
package tasks

import (
	"github.com/danangan/capri/backend-go/pkg/db"
	"github.com/danangan/capri/backend-go/pkg/llm"
)

const (
	DefaultTimeoutMinutes = 15
	MaxTimeoutMinutes     = 12 * 60
)

type RunStatus string

const (
	RunPending     RunStatus = "pending"
	RunInterrupted RunStatus = "interrupted"
	RunRunning     RunStatus = "running"
	RunSuccess     RunStatus = "success"
	RunFailed      RunStatus = "failed"
	RunCancelling  RunStatus = "cancelling"
	RunCancelled   RunStatus = "cancelled"
)

// Unfinished runs, which continue when the worker starts again.
var Unfinished = []RunStatus{RunRunning, RunCancelling, RunInterrupted}

type TaskStatus string

const (
	TaskScheduled   TaskStatus = "scheduled"
	TaskPending     TaskStatus = "pending"
	TaskRunning     TaskStatus = "running"
	TaskSuccess     TaskStatus = "success"
	TaskFailed      TaskStatus = "failed"
	TaskCancelling  TaskStatus = "cancelling"
	TaskCancelled   TaskStatus = "cancelled"
	TaskInterrupted TaskStatus = "interrupted"
)

// TaskDTO is a task. The user sets the fields up to Disabled; Pinned has its own action.
// The app sets the rest, which are nil in a new task or a change.
type TaskDTO struct {
	Instruction    string      `json:"instruction"`
	Title          *string     `json:"title"`
	Repos          []string    `json:"repos"`
	SystemPrompt   *string     `json:"system_prompt"`
	Model          *string     `json:"model"`
	TimeoutMinutes int         `json:"timeout_minutes"`
	Schedule       *string     `json:"schedule"`
	Timezone       *string     `json:"timezone"`
	Disabled       *bool       `json:"disabled"`
	Pinned         *bool       `json:"pinned"`
	PinnedAt       *string     `json:"pinned_at"`
	ID             *string     `json:"id"`
	Status         *TaskStatus `json:"status"`
	NextRunAt      *string     `json:"next_run_at"`
	CreatedAt      *string     `json:"created_at"`
	UpdatedAt      *string     `json:"updated_at"`
	Repo           *string     `json:"repo"`
	// When its latest run started. Only lists have it.
	LastRunAt *string `json:"last_run_at,omitempty"`
}

// RunDetail is a run with the task it belongs to. The run's page is reached by the run's
// id alone, so the task's id comes from the run.
type RunDetail struct {
	RunSummary
	Task TaskRef `json:"task"`
}

// TaskRef is the task a run belongs to, as the run's page shows it.
type TaskRef struct {
	ID          string  `json:"id"`
	Title       *string `json:"title"`
	Instruction string  `json:"instruction"`
}

// RunLogsPage is a page of a run's logs, and the run they belong to.
type RunLogsPage struct {
	Run RunSummary `json:"run"`
	db.Page[map[string]any]
}

// RunDTO is what the agent needs to do a run.
type RunDTO struct {
	ID             string   `json:"id"`
	TaskID         string   `json:"task_id"`
	Instruction    string   `json:"instruction"`
	Repo           *string  `json:"repo"`
	Repos          []string `json:"repos"`
	Model          *string  `json:"model"`
	SystemPrompt   *string  `json:"system_prompt"`
	TimeoutMinutes int      `json:"timeout_minutes"`
	// History is the agent's messages when it was interrupted, to continue from.
	History []llm.ChatMessage `json:"history,omitempty"`
}
