package tasks

import (
	"context"
	"encoding/json"
	"sort"
	"time"

	"github.com/danangan/capri/backend-go/pkg/db"
	"github.com/danangan/capri/backend-go/pkg/llm"
)

// TaskNotFoundError means the task, or the run, doesn't exist.
type TaskNotFoundError struct{}

func (e *TaskNotFoundError) Error() string { return "task not found" }

// RunNotFoundError means the run doesn't exist. The run's page notices it, and says so.
type RunNotFoundError struct{}

func (e *RunNotFoundError) Error() string { return "run not found" }

// TaskConflictError means the task exists, but its state doesn't allow the change.
type TaskConflictError struct{ Message string }

func (e *TaskConflictError) Error() string { return e.Message }

// TaskService decides when runs start and end, and
// what that changes in their tasks.
type TaskService struct {
	TaskStore *TaskStore
	RunStore  *RunStore
	// Optional. A model's context window, for the runs the API lists.
	ContextWindow func(model string) int
	// Optional. Cache for task token totals.
	Cache    TaskTokenCache
	CacheNow func() time.Time
}

type TaskTokenCache interface {
	Get(key string) (*string, error)
	Set(key, value, expiresAt string) error
	// Delete drops an entry, so the next Get recomputes it.
	Delete(key string) error
}

func NewTaskService(taskStore *TaskStore, runStore *RunStore) *TaskService {
	return &TaskService{TaskStore: taskStore, RunStore: runStore, CacheNow: time.Now}
}

func (s *TaskService) CreateTask(task TaskDTO) (string, error) {
	return s.TaskStore.CreateTask(task)
}

// StartNextRun continues the oldest interrupted run. Otherwise, it starts a run of the
// task that's been due the longest, or of the oldest pending one if no scheduled task is
// due or pending.
func (s *TaskService) StartNextRun() (*RunDTO, error) {
	if run, err := s.resumeNextRun(); err != nil || run != nil {
		return run, err
	}
	rows, err := s.TaskStore.ListStartableTasks()
	if err != nil {
		return nil, err
	}
	tasks := make([]TaskDTO, 0, len(rows))
	for _, row := range rows {
		tasks = append(tasks, toTask(row))
	}
	sort.SliceStable(tasks, func(i, j int) bool {
		left, right := runOrder(tasks[i]), runOrder(tasks[j])
		return left < right
	})
	for _, task := range tasks {
		if task.ID == nil {
			continue
		}
		// nil if it changed since it was listed, such as by being deleted
		run, err := s.startRun(*task.ID)
		if err != nil {
			return nil, err
		}
		if run != nil {
			return run, nil
		}
	}
	return nil, nil
}

func (s *TaskService) resumeNextRun() (*RunDTO, error) {
	runs, err := s.RunStore.ListUnfinishedRuns()
	if err != nil {
		return nil, err
	}
	for _, run := range runs {
		if run.Status != RunInterrupted {
			continue
		}
		runID := run.ID
		resumed, err := s.RunStore.ResumeRun(runID)
		if err != nil {
			return nil, err
		}
		if !resumed {
			continue
		}
		task, err := s.TaskStore.GetTask(context.Background(), run.TaskID)
		if err != nil {
			return nil, err
		}
		if task == nil {
			if err := s.FinishRun(runID, RunFailed, stringPtr("The task was deleted")); err != nil {
				return nil, err
			}
			continue
		}
		history, err := s.RunStore.GetHistory(context.Background(), runID)
		if err != nil {
			return nil, err
		}
		return toRun(runID, task, history, run.Model), nil
	}
	return nil, nil
}

func (s *TaskService) startRun(taskID string) (*RunDTO, error) {
	task, err := s.TaskStore.MarkStarted(taskID)
	if err != nil {
		return nil, err
	}
	if task == nil {
		return nil, nil
	}
	runID, err := s.RunStore.CreateRun(taskID, task.Model)
	if err != nil {
		return nil, err
	}
	// The API can delete a task until its run exists, but not after
	exists, err := s.TaskStore.GetTask(context.Background(), taskID)
	if err != nil {
		return nil, err
	}
	if exists == nil {
		_ = s.RunStore.DeleteRun(runID)
		return nil, nil
	}
	return toRun(runID, task, nil, task.Model), nil
}

// FinishRun does nothing if the run has already ended.
func (s *TaskService) FinishRun(runID string, status RunStatus, result *string) error {
	run, err := s.RunStore.GetRun(context.Background(), runID)
	if err != nil || run == nil {
		return err
	}
	finishedAt := db.Now()
	ended, err := s.RunStore.UpdateRun(runID, status, result, &finishedAt, Unfinished)
	if err != nil || !ended {
		return err
	}
	// The run's tokens are final now, so a total read before this is stale
	s.invalidateTaskTokens(run.TaskID)
	switch status {
	case RunFailed:
		if err := s.RunStore.AddLog(runID, map[string]any{"type": "error", "content": deref(result)}); err != nil {
			return err
		}
	case RunCancelled:
		if err := s.RunStore.AddLog(runID, map[string]any{"type": "cancelled", "content": "Cancelled by the user"}); err != nil {
			return err
		}
	}
	// Times that passed during the run are skipped
	return s.TaskStore.Reschedule(run.TaskID)
}

// ListUnfinishedRuns returns their IDs, oldest first, including interrupted ones.
func (s *TaskService) ListUnfinishedRuns() ([]string, error) {
	runs, err := s.RunStore.ListUnfinishedRuns()
	if err != nil {
		return nil, err
	}
	ids := make([]string, 0, len(runs))
	for _, run := range runs {
		ids = append(ids, run.ID)
	}
	return ids, nil
}

// HasActiveRun reports whether any task run is currently running or cancelling.
func (s *TaskService) HasActiveRun() (bool, error) {
	runs, err := s.RunStore.ListUnfinishedRuns()
	if err != nil {
		return false, err
	}
	for _, run := range runs {
		if run.Status == RunRunning || run.Status == RunCancelling {
			return true, nil
		}
	}
	return false, nil
}

// InterruptRun is for when the worker stops during it. It does nothing if it isn't
// running.
func (s *TaskService) InterruptRun(runID string) error {
	interrupted, err := s.RunStore.InterruptRun(runID)
	if err != nil || !interrupted {
		return err
	}
	return s.RunStore.AddLog(runID, map[string]any{
		"type":    "interrupted",
		"content": "The worker stopped. The run continues from here when it starts again.",
	})
}

// RecoverRuns is for a worker that's starting, after deleting the sandboxes of
// unfinished runs. Running ones were interrupted, so they continue, unless they were
// interrupted maxInterruptions times. Cancelling ones end. A maxInterruptions of 0
// disables the limit.
func (s *TaskService) RecoverRuns(maxInterruptions int) error {
	runs, err := s.RunStore.ListUnfinishedRuns()
	if err != nil {
		return err
	}
	for _, run := range runs {
		status := string(run.Status)
		runID := run.ID
		switch status {
		case string(RunCancelling):
			if err := s.FinishRun(runID, RunCancelled, nil); err != nil {
				return err
			}
		case string(RunRunning):
			if err := s.InterruptRun(runID); err != nil {
				return err
			}
		}
	}
	if maxInterruptions <= 0 {
		return nil
	}
	runs, err = s.RunStore.ListUnfinishedRuns()
	if err != nil {
		return err
	}
	for _, run := range runs {
		if run.Interruptions >= maxInterruptions {
			// Such as a run that makes the worker crash
			message := "Stopped after the worker was interrupted " +
				itoa(run.Interruptions) + " times during this run"
			if err := s.FinishRun(run.ID, RunFailed, &message); err != nil {
				return err
			}
		}
	}
	return nil
}

func (s *TaskService) SaveHistory(runID string, history []llm.ChatMessage) error {
	return s.RunStore.SaveHistory(runID, history)
}

// GetRun is what the agent needs to do it.
func (s *TaskService) GetRun(ctx context.Context, runID string) (*RunDTO, error) {
	run, err := s.RunStore.GetRun(ctx, runID)
	if err != nil || run == nil {
		return nil, err
	}
	task, err := s.TaskStore.GetTask(ctx, run.TaskID)
	if err != nil || task == nil {
		return nil, err
	}
	return toRun(runID, task, nil, run.Model), nil
}

// GetRunRow returns a run as it's stored, for the tools that read a run's context.
func (s *TaskService) GetRunRow(ctx context.Context, runID string) (*Run, error) {
	return s.RunStore.GetRun(ctx, runID)
}

// ListEarlierRuns returns the task's runs other than currentID, newest first.
func (s *TaskService) ListEarlierRuns(
	ctx context.Context,
	taskID, currentID string,
	limit int,
	status *RunStatus,
) ([]RunSummary, error) {
	return s.RunStore.ListEarlierRuns(ctx, taskID, currentID, limit, status)
}

func (s *TaskService) IsCancelling(runID string) bool {
	cancelling, err := s.RunStore.IsCancelling(runID)
	return err == nil && cancelling
}

func (s *TaskService) AddLog(runID string, log map[string]any) error {
	return s.RunStore.AddLog(runID, log)
}

func (s *TaskService) ListTasks(
	ctx context.Context,
	limit, offset int,
	search string,
	statuses []TaskStatus,
	scheduled *bool,
	pinned *bool,
) (db.Page[TaskDTO], error) {
	page, err := s.TaskStore.ListTasks(ctx, limit, offset, search, statuses, scheduled, pinned)
	if err != nil {
		return db.Page[TaskDTO]{}, err
	}
	items := make([]TaskDTO, 0, len(page.Items))
	for _, row := range page.Items {
		items = append(items, toTask(row))
	}
	return db.Page[TaskDTO]{Items: items, Total: page.Total}, nil
}

const taskTokenCacheTTL = time.Hour

func taskTokenCacheKey(taskID string) string { return "task_tokens:" + taskID }

// invalidateTaskTokens drops the task's cached totals, so the next read sums its runs
// again. Deleting an entry that isn't there is fine.
func (s *TaskService) invalidateTaskTokens(taskID string) {
	if s.Cache == nil {
		return
	}
	_ = s.Cache.Delete(taskTokenCacheKey(taskID))
}

func (s *TaskService) GetTask(ctx context.Context, taskID string) (*TaskWithStatus, error) {
	task, err := s.TaskStore.GetTask(ctx, taskID)
	if err != nil {
		return nil, err
	}
	if task == nil {
		return nil, &TaskNotFoundError{}
	}
	return task, nil
}

// GetTaskTokens returns the summed tokens of all runs for the task, cached for an hour.
func (s *TaskService) GetTaskTokens(ctx context.Context, taskID string) (TokenTotals, error) {
	task, err := s.TaskStore.GetTask(ctx, taskID)
	if err != nil {
		return TokenTotals{}, err
	}
	if task == nil {
		return TokenTotals{}, &TaskNotFoundError{}
	}
	key := taskTokenCacheKey(taskID)
	if s.Cache != nil {
		value, err := s.Cache.Get(key)
		if err != nil {
			return TokenTotals{}, err
		}
		if value != nil {
			var totals TokenTotals
			if err := json.Unmarshal([]byte(*value), &totals); err == nil {
				return totals, nil
			}
			// damaged entry: recompute
		}
	}
	totals, err := s.TaskStore.TokenTotals(ctx, taskID)
	if err != nil {
		return TokenTotals{}, err
	}
	if s.Cache != nil {
		data, err := json.Marshal(totals)
		if err == nil {
			_ = s.Cache.Set(key, string(data), db.ToText(s.CacheNow().Add(taskTokenCacheTTL)))
		}
	}
	return totals, nil
}

// UpdateTask replaces every field, except Disabled when it's nil. It's allowed while
// running, since a run copies the task when it starts.
func (s *TaskService) UpdateTask(ctx context.Context, taskID string, fields TaskDTO) (*TaskWithStatus, error) {
	changed, err := s.TaskStore.UpdateTask(taskID, fields)
	if err != nil {
		return nil, err
	}
	if !changed {
		return nil, &TaskNotFoundError{}
	}
	return s.GetTask(ctx, taskID)
}

func (s *TaskService) SetPinned(taskID string, pinned bool) (*TaskWithStatus, error) {
	changed, err := s.TaskStore.SetPinned(taskID, pinned)
	if err != nil {
		return nil, err
	}
	if !changed {
		return nil, &TaskNotFoundError{}
	}
	return s.GetTask(context.Background(), taskID)
}

func (s *TaskService) ListRuns(
	ctx context.Context,
	taskID string,
	limit, offset int,
	status *RunStatus,
	order string,
) (db.Page[RunSummary], error) {
	if _, err := s.GetTask(ctx, taskID); err != nil {
		return db.Page[RunSummary]{}, err
	}
	page, err := s.RunStore.ListRuns(ctx, taskID, limit, offset, status, order)
	if err == nil && s.ContextWindow != nil {
		for i := range page.Items {
			if page.Items[i].Model != nil {
				page.Items[i].ContextWindow = s.ContextWindow(*page.Items[i].Model)
			}
		}
	}
	return page, err
}

// AddUsage adds model calls' tokens to the run. A context of 0 keeps the saved one. It
// drops the task's cached totals, so the run's tokens show at the next read.
func (s *TaskService) AddUsage(runID string, inputTokens, outputTokens, contextTokens int) error {
	if err := s.RunStore.AddUsage(runID, inputTokens, outputTokens, contextTokens); err != nil {
		return err
	}
	if s.Cache == nil {
		return nil
	}
	run, err := s.RunStore.GetRun(context.Background(), runID)
	if err != nil || run == nil {
		return err
	}
	s.invalidateTaskTokens(run.TaskID)
	return nil
}

// GetRunLogs returns a page of the run's logs, oldest first unless order is "desc". The
// page holds the run too, so the logs page can say which one they belong to. It doesn't
// set the run's ContextWindow, which the logs page doesn't show.
func (s *TaskService) GetRunLogs(
	ctx context.Context,
	runID string,
	limit, offset int,
	order, search string,
) (RunLogsPage, error) {
	summary, err := s.RunStore.GetRunSummary(ctx, runID)
	if err != nil {
		return RunLogsPage{}, err
	}
	if summary == nil {
		return RunLogsPage{}, &RunNotFoundError{}
	}
	page, err := s.RunStore.GetLogPage(ctx, runID, limit, offset, order, search)
	if err != nil {
		return RunLogsPage{}, err
	}
	return RunLogsPage{Run: *summary, Page: page}, nil
}

// SearchRunLogs returns logs matching text, oldest first. The page holds the run too.
func (s *TaskService) SearchRunLogs(ctx context.Context, runID string, text string, limit, offset int) (RunLogsPage, error) {
	summary, err := s.RunStore.GetRunSummary(ctx, runID)
	if err != nil {
		return RunLogsPage{}, err
	}
	if summary == nil {
		return RunLogsPage{}, &RunNotFoundError{}
	}
	page, err := s.RunStore.SearchLogs(ctx, runID, text, limit, offset)
	if err != nil {
		return RunLogsPage{}, err
	}
	return RunLogsPage{Run: *summary, Page: page}, nil
}

// GetRunDetail returns a run as its own page shows it, with the task it belongs to. The
// page is reached by the run's id alone, so the task's id comes from the run.
func (s *TaskService) GetRunDetail(ctx context.Context, runID string) (*RunDetail, error) {
	run, err := s.RunStore.GetRun(ctx, runID)
	if err != nil {
		return nil, err
	}
	if run == nil {
		return nil, &RunNotFoundError{}
	}
	task, err := s.GetTask(ctx, run.TaskID)
	if err != nil {
		return nil, err
	}
	detail := RunDetail{
		RunSummary: withResultSummary(RunSummary{
			ID: run.ID, Model: run.Model, Status: run.Status, Result: run.Result,
			StartedAt: run.StartedAt, FinishedAt: run.FinishedAt,
			InputTokens: run.InputTokens, OutputTokens: run.OutputTokens,
			ContextTokens: run.ContextTokens,
		}),
		Task: TaskRef{ID: task.ID, Title: task.Title, Instruction: task.Instruction},
	}
	if s.ContextWindow != nil && detail.Model != nil {
		detail.ContextWindow = s.ContextWindow(*detail.Model)
	}
	return &detail, nil
}

// GetLatestRunLog returns the run's newest log, or nil if it has none.
func (s *TaskService) GetLatestRunLog(ctx context.Context, runID string) (map[string]any, error) {
	run, err := s.RunStore.GetRun(ctx, runID)
	if err != nil {
		return nil, err
	}
	if run == nil {
		return nil, &RunNotFoundError{}
	}
	return s.RunStore.GetLatestLog(ctx, runID)
}

func (s *TaskService) RetryTask(taskID string) error {
	changed, err := s.TaskStore.RetryTask(taskID)
	if err != nil {
		return err
	}
	if changed {
		return nil
	}
	task, err := s.GetTask(context.Background(), taskID)
	if err != nil {
		return err
	}
	if task.Disabled {
		return &TaskConflictError{Message: "Enable the task to run it"}
	}
	return &TaskConflictError{Message: "Only a finished task can be rerun"}
}

// CancelTask stops a pending or running task. A schedule's later runs still happen.
func (s *TaskService) CancelTask(taskID string) error {
	changed, err := s.TaskStore.CancelTask(taskID)
	if err != nil {
		return err
	}
	return s.checkChanged(changed, taskID, "Only a pending or running task can be cancelled")
}

// DisableTask stops a schedule's later runs. Its current run, if any, continues.
func (s *TaskService) DisableTask(taskID string) error {
	return s.setDisabled(taskID, true)
}

func (s *TaskService) EnableTask(taskID string) error {
	return s.setDisabled(taskID, false)
}

func (s *TaskService) DeleteTask(taskID string) error {
	changed, err := s.TaskStore.DeleteTask(taskID)
	if err != nil {
		return err
	}
	return s.checkChanged(changed, taskID, "A running task can't be deleted")
}

// DeleteTasks keeps running tasks without stopping the others, and ignores missing ones.
// It returns the ones it kept.
func (s *TaskService) DeleteTasks(taskIDs []string) ([]string, error) {
	seen := map[string]bool{}
	kept := []string{}
	for _, taskID := range taskIDs {
		if seen[taskID] {
			continue
		}
		seen[taskID] = true
		deleted, err := s.TaskStore.DeleteTask(taskID)
		if err != nil {
			return nil, err
		}
		if deleted {
			continue
		}
		exists, err := s.TaskStore.GetTask(context.Background(), taskID)
		if err != nil {
			return nil, err
		}
		if exists != nil {
			kept = append(kept, taskID)
		}
	}
	return kept, nil
}

func (s *TaskService) setDisabled(taskID string, disabled bool) error {
	changed, err := s.TaskStore.SetDisabled(taskID, disabled)
	if err != nil {
		return err
	}
	if changed {
		return nil
	}
	task, err := s.GetTask(context.Background(), taskID)
	if err != nil {
		return err
	}
	// Idempotent no-op: the scheduled task is already in the requested state.
	if task.Schedule != nil && task.Disabled == disabled {
		return nil
	}
	return &TaskConflictError{Message: "Only a scheduled task can be disabled or enabled"}
}

func (s *TaskService) checkChanged(changed bool, taskID, conflict string) error {
	if changed {
		return nil
	}
	if _, err := s.GetTask(context.Background(), taskID); err != nil {
		return err
	}
	return &TaskConflictError{Message: conflict}
}

func toTask(task TaskWithStatus) TaskDTO {
	return TaskDTO{
		ID: &task.ID, Title: task.Title, Instruction: task.Instruction, Repos: task.Repos,
		SystemPrompt: task.SystemPrompt, Model: task.Model, TimeoutMinutes: task.TimeoutMinutes,
		Status: &task.Status, Schedule: task.Schedule, Timezone: task.Timezone,
		NextRunAt: task.NextRunAt, Disabled: &task.Disabled, Pinned: &task.Pinned, PinnedAt: task.PinnedAt,
		CreatedAt: &task.CreatedAt,
		UpdatedAt: &task.UpdatedAt, Repo: task.Repo, LastRunAt: task.LastRunAt,
	}
}

func toRun(runID string, task *TaskWithStatus, history []llm.ChatMessage, model *string) *RunDTO {
	return &RunDTO{
		ID: runID, TaskID: task.ID, Instruction: task.Instruction, Repo: task.Repo,
		Repos: task.Repos, Model: model, SystemPrompt: task.SystemPrompt,
		TimeoutMinutes: task.TimeoutMinutes, History: history,
	}
}

// runOrder orders scheduled tasks first, due the longest first, then the oldest
// one-time ones.
func runOrder(task TaskDTO) string {
	if task.Schedule == nil {
		return "1|" + deref(task.CreatedAt)
	}
	next := ""
	if task.NextRunAt != nil {
		next = *task.NextRunAt
	}
	return "0|" + next + "|" + deref(task.CreatedAt)
}

func deref(value *string) string {
	if value == nil {
		return ""
	}
	return *value
}

func stringPtr(value string) *string { return &value }

func itoa(value int) string {
	if value == 0 {
		return "0"
	}
	digits := ""
	for value > 0 {
		digits = string(rune('0'+value%10)) + digits
		value /= 10
	}
	return digits
}
