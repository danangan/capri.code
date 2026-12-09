package tasks

type Run struct {
	ID            string  `json:"id"`
	TaskID        string  `json:"task_id"`
	Status        string  `json:"status"`
	Result        *string `json:"result"`
	StartedAt     string  `json:"started_at"`
	FinishedAt    *string `json:"finished_at"`
	History       *string `json:"history"`
	Interruptions int     `json:"interruptions"`
}

// Task has runs, and a run has logs.
type Task struct {
	ID             string   `json:"id"`
	Title          *string  `json:"title"`
	Instruction    string   `json:"instruction"`
	SystemPrompt   *string  `json:"system_prompt"`
	Repo           *string  `json:"repo"`
	Repos          []string `json:"repos"`
	BaseBranch     *string  `json:"base_branch"`
	Model          *string  `json:"model"`
	TimeoutMinutes int      `json:"timeout_minutes"`
	Queued         bool     `json:"queued"`
	Schedule       *string  `json:"schedule"`
	Timezone       *string  `json:"timezone"`
	NextRunAt      *string  `json:"next_run_at"`
	Disabled       bool     `json:"disabled"`
	CreatedAt      string   `json:"created_at"`
	UpdatedAt      string   `json:"updated_at"`
}

type Log struct {
	ID    int            `json:"id"`
	RunID string         `json:"run_id"`
	Log   map[string]any `json:"log"`
}
