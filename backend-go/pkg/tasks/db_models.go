package tasks

import "gorm.io/gorm"

// Task has runs, and a run has logs. The API returns it as TaskWithStatus.
type Task struct {
	ID             string   `json:"id" gorm:"primaryKey"`
	Title          *string  `json:"title"`
	Instruction    string   `json:"instruction"`
	SystemPrompt   *string  `json:"system_prompt"`
	Repo           *string  `json:"repo"`
	Repos          []string `json:"repos" gorm:"serializer:json"`
	BaseBranch     *string  `json:"-"`
	Model          *string  `json:"model"`
	TimeoutMinutes int      `json:"timeout_minutes"`
	Queued         bool     `json:"-"`
	Schedule       *string  `json:"schedule"`
	Timezone       *string  `json:"timezone"`
	NextRunAt      *string  `json:"next_run_at"`
	Disabled       bool     `json:"disabled"`
	Pinned         bool     `json:"pinned"`
	PinnedAt       *string  `json:"pinned_at"`
	CreatedAt      string   `json:"created_at"`
	UpdatedAt      string   `json:"updated_at"`
}

func (Task) TableName() string { return "tasks" }

func (t *Task) AfterFind(*gorm.DB) error {
	if t.Repos == nil {
		t.Repos = []string{}
	}
	return nil
}

// TaskWithStatus is a task and its status, which isn't stored: see statusExpr.
type TaskWithStatus struct {
	Task
	Status TaskStatus `json:"status" gorm:"->"`
	// Of all its runs
	InputTokens  int `json:"input_tokens" gorm:"->"`
	OutputTokens int `json:"output_tokens" gorm:"->"`
	// When its latest run started. Only lists have it.
	LastRunAt *string `json:"last_run_at,omitempty" gorm:"->"`
}

type Run struct {
	ID            string    `json:"id" gorm:"primaryKey"`
	TaskID        string    `json:"task_id"`
	Model         *string   `json:"model"`
	Status        RunStatus `json:"status"`
	Result        *string   `json:"result"`
	StartedAt     string    `json:"started_at"`
	FinishedAt    *string   `json:"finished_at"`
	History       *string   `json:"-"`
	Interruptions int       `json:"interruptions"`
	InputTokens   int       `json:"input_tokens"`
	OutputTokens  int       `json:"output_tokens"`
	// The conversation's size at the last model call
	ContextTokens int `json:"context_tokens"`
}

func (Run) TableName() string { return "runs" }

// RunSummary is a run in a task's list, with what its result reports.
type RunSummary struct {
	ID            string    `json:"id"`
	Model         *string   `json:"model"`
	Status        RunStatus `json:"status"`
	Result        *string   `json:"result"`
	StartedAt     string    `json:"started_at"`
	FinishedAt    *string   `json:"finished_at"`
	InputTokens   int       `json:"input_tokens"`
	OutputTokens  int       `json:"output_tokens"`
	ContextTokens int       `json:"context_tokens"`
	// The run's model's, which isn't stored
	ContextWindow int         `json:"context_window" gorm:"-"`
	PRURL         *string     `json:"pr_url" gorm:"-"`
	Results       []RunResult `json:"results" gorm:"-"`
}

type RunResult struct {
	Title string `json:"title"`
	Value string `json:"value"`
}

// Log is one step of a run, as JSON. Its ID is the seq the API pages by.
type Log struct {
	ID    int `gorm:"primaryKey"`
	RunID string
	Log   string
}

func (Log) TableName() string { return "logs" }
