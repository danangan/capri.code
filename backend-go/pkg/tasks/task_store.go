package tasks

import (
	"context"

	"gorm.io/gorm"

	"github.com/danangan/capri/backend-go/pkg/db"
)

// TaskStore stores tasks. RunStore runs the queued and due ones.
type TaskStore struct {
	*db.BaseStore
}

func NewTaskStore(path string) (*TaskStore, error) {
	store, err := db.NewBaseStore(path)
	if err != nil {
		return nil, err
	}
	return &TaskStore{BaseStore: store}, nil
}

// statusExpr is the task's latest run's status, unless the task is waiting for a run or
// was cancelled before its first one.
const statusExpr = `CASE WHEN queued = 1 THEN 'pending' ELSE COALESCE(
	(SELECT runs.status FROM runs WHERE runs.task_id = tasks.id
	 ORDER BY runs.started_at DESC, runs.rowid DESC LIMIT 1),
	CASE WHEN schedule IS NULL THEN 'cancelled' ELSE 'scheduled' END) END`

// latestRunStatus is the latest run status per task, materialized once (not per row).
const latestRunStatus = `(SELECT task_id, status FROM (
	SELECT task_id, status, ROW_NUMBER() OVER (
		PARTITION BY task_id ORDER BY started_at DESC, rowid DESC
	) AS rn FROM runs
) WHERE rn = 1)`

const statusExprJoined = `CASE WHEN tasks.queued = 1 THEN 'pending' ELSE COALESCE(
	latest_runs.status,
	CASE WHEN tasks.schedule IS NULL THEN 'cancelled' ELSE 'scheduled' END) END`

// startableExpr takes the time now.
const startableExpr = "disabled = 0 AND (queued = 1 OR (next_run_at <= ? AND (" + statusExpr + ") NOT IN ?))"

// withStatus selects tasks as TaskWithStatus. Token totals are loaded separately so
// listing and opening a task doesn't wait on summing every run.
func withStatus(tx *gorm.DB) *gorm.DB {
	return tx.Model(&Task{}).Select("tasks.*, (" + statusExpr + ") AS status")
}

type TokenTotals struct {
	InputTokens  int `json:"input_tokens"`
	OutputTokens int `json:"output_tokens"`
}

// TokenTotals sums the tokens of all runs for the task.
func (s *TaskStore) TokenTotals(ctx context.Context, taskID string) (TokenTotals, error) {
	var totals TokenTotals
	err := s.DB.WithContext(ctx).Model(&Run{}).
		Select("COALESCE(SUM(input_tokens), 0) AS input_tokens, COALESCE(SUM(output_tokens), 0) AS output_tokens").
		Where("task_id = ?", taskID).Take(&totals).Error
	return totals, err
}

func (s *TaskStore) CreateTask(fields TaskDTO) (string, error) {
	time := db.Now()
	disabled := fields.Disabled != nil && *fields.Disabled && fields.Schedule != nil
	nextRunAt, err := nextRunAt(fields.Schedule, fields.Timezone, disabled)
	if err != nil {
		return "", err
	}
	task := Task{ID: db.UUID(), Queued: fields.Schedule == nil, Disabled: disabled, NextRunAt: nextRunAt, CreatedAt: time, UpdatedAt: time}
	setEditable(&task, fields)
	return task.ID, s.DB.Create(&task).Error
}

// UpdateTask replaces what the task's next run does. A run in progress continues, and
// then the new schedule decides the next one. It returns false if it doesn't exist.
func (s *TaskStore) UpdateTask(taskID string, fields TaskDTO) (bool, error) {
	changed := false
	err := s.Transaction(context.Background(), func(tx *gorm.DB) error {
		task, err := selectTask(tx, taskID)
		if err != nil || task == nil {
			return err
		}
		becomingOneTime := task.Schedule != nil && fields.Schedule == nil
		becomingScheduled := task.Schedule == nil && fields.Schedule != nil
		disabled := task.Disabled
		if fields.Disabled != nil {
			disabled = *fields.Disabled
		}
		setEditable(&task.Task, fields)
		// Removing the schedule makes it a one-time task, which can't be disabled
		task.Disabled = disabled && fields.Schedule != nil
		updates := map[string]any{
			"title": task.Title, "instruction": task.Instruction, "system_prompt": task.SystemPrompt,
			"repo": task.Repo, "repos": db.JSON(task.Repos), "base_branch": task.BaseBranch,
			"model": task.Model, "timeout_minutes": task.TimeoutMinutes, "schedule": task.Schedule,
			"timezone": task.Timezone, "disabled": task.Disabled, "queued": task.Queued && !task.Disabled,
		}
		// Converting a one-time task to scheduled should behave like creating a
		// scheduled task: not queued for an immediate run. This also prevents a
		// disabled scheduled conversion from keeping a leftover queued flag.
		if becomingScheduled {
			updates["queued"] = false
		}
		// Converting a scheduled task to one-time should behave like creating a
		// one-time task: queued for an immediate run when it never ran, so it
		// doesn't end up derived as cancelled and unrunnable.
		if becomingOneTime && !task.Queued {
			var runs int64
			if err := tx.Model(&Run{}).Where("task_id = ?", taskID).Count(&runs).Error; err != nil {
				return err
			}
			if runs == 0 {
				updates["queued"] = true
			}
		}
		if err := tx.Model(&Task{}).Where("id = ?", taskID).Updates(updates).Error; err != nil {
			return err
		}
		changed = true
		return reschedule(tx, taskID)
	})
	return changed, err
}

// SetDisabled disables a scheduled task or enables it. Returns false if it doesn't
// exist or has no schedule.
func (s *TaskStore) SetDisabled(taskID string, disabled bool) (bool, error) {
	changed := false
	err := s.Transaction(context.Background(), func(tx *gorm.DB) error {
		task, err := selectTask(tx, taskID)
		if err != nil || task == nil || task.Schedule == nil || task.Disabled == disabled {
			return err
		}
		if err := tx.Model(&Task{}).Where("id = ?", taskID).Updates(map[string]any{
			"disabled": disabled, "queued": task.Queued && !disabled,
		}).Error; err != nil {
			return err
		}
		changed = true
		return reschedule(tx, taskID)
	})
	return changed, err
}

// GetTask returns nil if it doesn't exist.
func (s *TaskStore) GetTask(ctx context.Context, taskID string) (*TaskWithStatus, error) {
	return selectTask(s.DB.WithContext(ctx), taskID)
}

// ListTasks returns a page of matching tasks, newest first, and the total. It searches
// the title, instruction and repo.
func (s *TaskStore) ListTasks(
	ctx context.Context,
	limit, offset int,
	search string,
	statuses []TaskStatus,
	scheduled *bool,
	pinned *bool,
) (db.Page[TaskWithStatus], error) {
	// `repos` holds the whole list as JSON text, so a substring match finds the
	// task by any configured repository, not only by the first one (#164).
	condition, args := db.Contains(search, "title", "instruction", "repo", "repos")
	// Use the joined latest-run status when filtering by status so the count/page
	// don't evaluate a correlated scalar subquery once per task row (issue #167).
	var query *gorm.DB
	if len(statuses) > 0 {
		query = s.DB.WithContext(ctx).Table("tasks").
			Select("tasks.*, ("+statusExprJoined+") AS status").
			Joins("LEFT JOIN "+latestRunStatus+" AS latest_runs ON latest_runs.task_id = tasks.id").
			Where(condition, args...).
			Where("("+statusExprJoined+") IN ?", statuses)
	} else {
		query = withStatus(s.DB.WithContext(ctx)).Where(condition, args...)
	}
	if scheduled != nil {
		if *scheduled {
			query = query.Where("tasks.schedule IS NOT NULL")
		} else {
			query = query.Where("tasks.schedule IS NULL")
		}
	}
	if pinned != nil {
		query = query.Where("tasks.pinned = ?", *pinned)
	}
	return db.GetPage[TaskWithStatus](query, "tasks.updated_at DESC, tasks.created_at DESC, tasks.rowid DESC", limit, offset)
}

// SetPinned returns false if the task doesn't exist.
func (s *TaskStore) SetPinned(taskID string, pinned bool) (bool, error) {
	values := map[string]any{"pinned": pinned, "pinned_at": nil}
	if pinned {
		values["pinned_at"] = db.Now()
	}
	result := s.DB.Model(&Task{}).Where("id = ?", taskID).Updates(values)
	return result.RowsAffected > 0, result.Error
}

// SetPinnedAt updates the pinned order timestamp for a pinned task.
func (s *TaskStore) SetPinnedAt(taskID string, pinnedAt string) error {
	return s.DB.Model(&Task{}).Where("id = ? AND pinned = ?", taskID, true).Update("pinned_at", pinnedAt).Error
}

// ListStartableTasks returns the tasks a run can start for.
func (s *TaskStore) ListStartableTasks() ([]TaskWithStatus, error) {
	tasks := []TaskWithStatus{}
	err := withStatus(s.DB).Where(startableExpr, db.Now(), Unfinished).
		Order("CASE WHEN schedule IS NULL THEN 1 ELSE 0 END, next_run_at, created_at").
		Find(&tasks).Error
	return tasks, err
}

// MarkStarted takes it out of the queue and schedules its next run, so missed times run
// once. It returns it as it was, or nil if it can't start.
func (s *TaskStore) MarkStarted(taskID string) (*TaskWithStatus, error) {
	var started *TaskWithStatus
	err := s.Transaction(context.Background(), func(tx *gorm.DB) error {
		var task TaskWithStatus
		found, err := db.Found(&task, withStatus(tx).Where("id = ?", taskID).
			Where(startableExpr, db.Now(), Unfinished).Take(&task).Error)
		if err != nil || found == nil {
			return err
		}
		started = found
		if err := tx.Model(&Task{}).Where("id = ?", taskID).Update("queued", false).Error; err != nil {
			return err
		}
		return reschedule(tx, taskID)
	})
	return started, err
}

func (s *TaskStore) Reschedule(taskID string) error {
	return s.Transaction(context.Background(), func(tx *gorm.DB) error {
		return reschedule(tx, taskID)
	})
}

// CancelTask takes a pending task out of the queue, or asks the worker to cancel its run.
// It returns false if it's neither pending nor running. Schedules continue.
func (s *TaskStore) CancelTask(taskID string) (bool, error) {
	changed := false
	err := s.Transaction(context.Background(), func(tx *gorm.DB) error {
		result := tx.Model(&Task{}).Where("id = ? AND queued = 1", taskID).Update("queued", false)
		if result.Error != nil {
			return result.Error
		}
		if result.RowsAffected == 0 {
			result = tx.Model(&Run{}).Where("task_id = ? AND status IN ?", taskID, Unfinished).
				Update("status", RunCancelling)
			if result.Error != nil {
				return result.Error
			}
		}
		if result.RowsAffected == 0 {
			return nil
		}
		changed = true
		return tx.Model(&Task{}).Where("id = ?", taskID).Update("updated_at", db.Now()).Error
	})
	return changed, err
}

// RetryTask queues another run of a finished task, including a successful one. It
// returns false if it's disabled, still running, cancelling or already queued.
func (s *TaskStore) RetryTask(taskID string) (bool, error) {
	statuses := []string{string(TaskPending)}
	for _, status := range Unfinished {
		statuses = append(statuses, string(status))
	}
	result := s.DB.Model(&Task{}).
		Where("id = ? AND disabled = 0 AND ("+statusExpr+") NOT IN ?", taskID, statuses).
		Updates(map[string]any{"queued": true, "updated_at": db.Now()})
	return result.RowsAffected > 0, result.Error
}

// DeleteTask also deletes its runs and logs. It returns false if the task doesn't exist
// or has an unfinished run.
func (s *TaskStore) DeleteTask(taskID string) (bool, error) {
	deleted := false
	err := s.Session(context.Background(), func(tx *gorm.DB) error {
		result := tx.Where("id = ? AND ("+statusExpr+") NOT IN ?", taskID, Unfinished).Delete(&Task{})
		if result.Error != nil || result.RowsAffected == 0 {
			return result.Error
		}
		deleted = true
		runs := tx.Model(&Run{}).Select("id").Where("task_id = ?", taskID)
		if err := tx.Where("run_id IN (?)", runs).Delete(&Log{}).Error; err != nil {
			return err
		}
		return tx.Delete(&Run{}, "task_id = ?", taskID).Error
	})
	return deleted, err
}

func selectTask(tx *gorm.DB, taskID string) (*TaskWithStatus, error) {
	var task TaskWithStatus
	return db.Found(&task, withStatus(tx).Where("id = ?", taskID).Take(&task).Error)
}

func reschedule(tx *gorm.DB, taskID string) error {
	task, err := selectTask(tx, taskID)
	if err != nil || task == nil {
		return err
	}
	next, err := nextRunAt(task.Schedule, task.Timezone, task.Disabled)
	if err != nil {
		return err
	}
	return tx.Model(&Task{}).Where("id = ?", taskID).
		Updates(map[string]any{"next_run_at": next, "updated_at": db.Now()}).Error
}

func nextRunAt(schedule, timezone *string, disabled bool) (*string, error) {
	if schedule == nil || disabled {
		return nil, nil
	}
	value, err := NextRun(*schedule, NormalizeTimezone(timezone), nil)
	if err != nil {
		return nil, err
	}
	text := db.ToText(value)
	return &text, nil
}

// setEditable sets what the user can change.
func setEditable(task *Task, fields TaskDTO) {
	task.Title = fields.Title
	task.Instruction = fields.Instruction
	task.SystemPrompt = fields.SystemPrompt
	task.Repos = fields.Repos
	if task.Repos == nil {
		task.Repos = []string{}
	}
	task.Repo = nil
	if len(task.Repos) > 0 {
		task.Repo = &task.Repos[0]
	}
	task.BaseBranch = nil
	task.Model = fields.Model
	task.TimeoutMinutes = fields.TimeoutMinutes
	task.Schedule = fields.Schedule
	task.Timezone = nil
	if fields.Schedule != nil {
		zone := NormalizeTimezone(fields.Timezone)
		task.Timezone = &zone
	}
}
