package tasks

import (
	"context"
	"database/sql"
	"encoding/json"
	"fmt"
	"strings"

	"github.com/danangrahma/capri-backend-go/internal/capri/core/db"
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

var taskColumns = []string{
	"id", "title", "instruction", "system_prompt", "repo", "repos", "model",
	"timeout_minutes", statusExpr + " AS status", "schedule", "timezone", "next_run_at",
	"disabled", "created_at", "updated_at",
}

func taskSelect() string {
	return "SELECT " + strings.Join(taskColumns, ", ") + " FROM tasks"
}

func (s *TaskStore) CreateTask(fields TaskDTO) (string, error) {
	taskID := db.UUID()
	time := db.Now()
	queued := fields.Schedule == nil
	disabled := fields.Disabled != nil && *fields.Disabled && fields.Schedule != nil
	nextRunAt, err := nextRunAt(fields.Schedule, fields.Timezone, disabled)
	if err != nil {
		return "", err
	}
	editable := editableFields(fields)
	_, err = s.Engine.DB.ExecContext(context.Background(), `
		INSERT INTO tasks (id, title, instruction, system_prompt, repo, repos, base_branch,
			model, timeout_minutes, queued, schedule, timezone, next_run_at, disabled,
			created_at, updated_at)
		VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
		taskID, editable["title"], editable["instruction"], editable["system_prompt"],
		editable["repo"], editable["repos"], editable["base_branch"], editable["model"],
		editable["timeout_minutes"], boolInt(queued), editable["schedule"], editable["timezone"],
		nextRunAt, boolInt(disabled), time, time,
	)
	if err != nil {
		return "", err
	}
	return taskID, nil
}

// UpdateTask replaces what the task's next run does. A run in progress continues, and
// then the new schedule decides the next one. It returns false if it doesn't exist.
func (s *TaskStore) UpdateTask(taskID string, fields TaskDTO) (bool, error) {
	changed := false
	err := s.Transaction(context.Background(), func(conn *sql.Conn) error {
		row, err := selectTask(conn, taskID)
		if err != nil || row == nil {
			return err
		}
		editable := editableFields(fields)
		disabled := db.Bool(row, "disabled")
		if fields.Disabled != nil {
			disabled = *fields.Disabled
		}
		// Removing the schedule makes it a one-time task, which can't be disabled
		disabled = disabled && fields.Schedule != nil
		if _, err := conn.ExecContext(context.Background(), `
			UPDATE tasks SET title = ?, instruction = ?, system_prompt = ?, repo = ?,
				repos = ?, base_branch = ?, model = ?, timeout_minutes = ?, schedule = ?,
				timezone = ?, disabled = ? WHERE id = ?`,
			editable["title"], editable["instruction"], editable["system_prompt"], editable["repo"],
			editable["repos"], editable["base_branch"], editable["model"], editable["timeout_minutes"],
			editable["schedule"], editable["timezone"], boolInt(disabled), taskID,
		); err != nil {
			return err
		}
		changed = true
		return rescheduleConn(conn, taskID)
	})
	return changed, err
}

// SetDisabled disables a scheduled task or enables it. Returns false if it doesn't
// exist or has no schedule.
func (s *TaskStore) SetDisabled(taskID string, disabled bool) (bool, error) {
	changed := false
	err := s.Transaction(context.Background(), func(conn *sql.Conn) error {
		row, err := selectTask(conn, taskID)
		if err != nil || row == nil || row["schedule"] == nil {
			return err
		}
		if db.Bool(row, "disabled") != disabled {
			queued := db.Bool(row, "queued") && !disabled
			if _, err := conn.ExecContext(context.Background(),
				`UPDATE tasks SET disabled = ?, queued = ? WHERE id = ?`,
				boolInt(disabled), boolInt(queued), taskID); err != nil {
				return err
			}
			changed = true
			return rescheduleConn(conn, taskID)
		}
		return nil
	})
	return changed, err
}

func (s *TaskStore) GetTask(taskID string) (db.Row, error) {
	rows, err := s.QueryRows(context.Background(), taskSelect()+" WHERE id = ?", taskID)
	if err != nil {
		return nil, err
	}
	if len(rows) == 0 {
		return nil, nil
	}
	return normalizeTask(rows[0])
}

// ListTasks returns a page of matching tasks, newest first, and the total. It searches
// the title, instruction and repo.
func (s *TaskStore) ListTasks(
	limit, offset int,
	search string,
	statuses []TaskStatus,
	scheduled *bool,
) (db.Page[db.Row], error) {
	condition, args := db.Contains(search, "title", "instruction", "repo")
	query := taskSelect() + " WHERE " + condition
	if len(statuses) > 0 {
		placeholders := make([]string, len(statuses))
		for i, status := range statuses {
			placeholders[i] = "?"
			args = append(args, string(status))
		}
		query += " AND (" + statusExpr + ") IN (" + strings.Join(placeholders, ", ") + ")"
	}
	if scheduled != nil {
		if *scheduled {
			query += " AND schedule IS NOT NULL"
		} else {
			query += " AND schedule IS NULL"
		}
	}
	page, err := s.GetPage(context.Background(), query, args, "created_at DESC, rowid DESC", limit, offset)
	if err != nil {
		return page, err
	}
	for i, row := range page.Items {
		normalized, err := normalizeTask(row)
		if err != nil {
			return page, err
		}
		page.Items[i] = normalized
	}
	return page, nil
}

// ListStartableTasks returns the tasks a run can start for.
func (s *TaskStore) ListStartableTasks() ([]db.Row, error) {
	query := taskSelect() + " WHERE " + startableExpr() +
		" ORDER BY CASE WHEN schedule IS NULL THEN 1 ELSE 0 END, next_run_at, created_at"
	args := []any{db.Now()}
	for _, status := range Unfinished {
		args = append(args, string(status))
	}
	rows, err := s.QueryRows(context.Background(), query, args...)
	if err != nil {
		return nil, err
	}
	for i, row := range rows {
		normalized, err := normalizeTask(row)
		if err != nil {
			return nil, err
		}
		rows[i] = normalized
	}
	return rows, nil
}

// MarkStarted takes it out of the queue and schedules its next run, so missed times run
// once. It returns it as it was, or nil if it can't start.
func (s *TaskStore) MarkStarted(taskID string) (db.Row, error) {
	var row db.Row
	err := s.Transaction(context.Background(), func(conn *sql.Conn) error {
		args := []any{taskID, db.Now()}
		for _, status := range Unfinished {
			args = append(args, string(status))
		}
		rows, err := conn.QueryContext(context.Background(),
			taskSelect()+" WHERE id = ? AND "+startableExpr(), args...)
		if err != nil {
			return err
		}
		items, err := db.ScanRows(rows)
		rows.Close()
		if err != nil {
			return err
		}
		if len(items) == 0 {
			return nil
		}
		normalized, err := normalizeTask(items[0])
		if err != nil {
			return err
		}
		row = normalized
		if _, err := conn.ExecContext(context.Background(),
			`UPDATE tasks SET queued = 0 WHERE id = ?`, taskID); err != nil {
			return err
		}
		return rescheduleConn(conn, taskID)
	})
	return row, err
}

func (s *TaskStore) Reschedule(taskID string) error {
	return s.Transaction(context.Background(), func(conn *sql.Conn) error {
		return rescheduleConn(conn, taskID)
	})
}

// CancelTask takes a pending task out of the queue, or asks the worker to cancel its run.
// It returns false if it's neither pending nor running. Schedules continue.
func (s *TaskStore) CancelTask(taskID string) (bool, error) {
	changed := false
	err := s.Transaction(context.Background(), func(conn *sql.Conn) error {
		result, err := conn.ExecContext(context.Background(),
			`UPDATE tasks SET queued = 0 WHERE id = ? AND queued = 1`, taskID)
		if err != nil {
			return err
		}
		if db.RowsChanged(result) > 0 {
			changed = true
		} else {
			placeholders := placeholdersFor(Unfinished)
			args := []any{string(RunCancelling), taskID}
			for _, status := range Unfinished {
				args = append(args, string(status))
			}
			result, err = conn.ExecContext(context.Background(),
				`UPDATE runs SET status = ? WHERE task_id = ? AND status IN (`+placeholders+`)`, args...)
			if err != nil {
				return err
			}
			if db.RowsChanged(result) > 0 {
				changed = true
			}
		}
		if changed {
			_, err = conn.ExecContext(context.Background(),
				`UPDATE tasks SET updated_at = ? WHERE id = ?`, db.Now(), taskID)
		}
		return err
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
	placeholders := strings.TrimSuffix(strings.Repeat("?,", len(statuses)), ",")
	args := []any{db.Now(), taskID}
	for _, status := range statuses {
		args = append(args, status)
	}
	result, err := s.Engine.DB.ExecContext(context.Background(),
		`UPDATE tasks SET queued = 1, updated_at = ? WHERE id = ? AND disabled = 0
		 AND (`+statusExpr+`) NOT IN (`+placeholders+`)`, args...)
	if err != nil {
		return false, err
	}
	return db.RowsChanged(result) > 0, nil
}

// DeleteTask also deletes its runs and logs. It returns false if the task doesn't exist
// or has an unfinished run.
func (s *TaskStore) DeleteTask(taskID string) (bool, error) {
	deleted := false
	err := s.Session(context.Background(), func(conn *sql.Conn) error {
		placeholders := placeholdersFor(Unfinished)
		args := []any{taskID}
		for _, status := range Unfinished {
			args = append(args, string(status))
		}
		result, err := conn.ExecContext(context.Background(),
			`DELETE FROM tasks WHERE id = ? AND (`+statusExpr+`) NOT IN (`+placeholders+`)`, args...)
		if err != nil || db.RowsChanged(result) == 0 {
			return err
		}
		deleted = true
		if _, err := conn.ExecContext(context.Background(),
			`DELETE FROM logs WHERE run_id IN (SELECT id FROM runs WHERE task_id = ?)`, taskID); err != nil {
			return err
		}
		_, err = conn.ExecContext(context.Background(), `DELETE FROM runs WHERE task_id = ?`, taskID)
		return err
	})
	return deleted, err
}

func selectTask(conn *sql.Conn, taskID string) (db.Row, error) {
	rows, err := conn.QueryContext(context.Background(), taskSelect()+" WHERE id = ?", taskID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items, err := db.ScanRows(rows)
	if err != nil || len(items) == 0 {
		return nil, err
	}
	return normalizeTask(items[0])
}

func rescheduleConn(conn *sql.Conn, taskID string) error {
	row, err := selectTask(conn, taskID)
	if err != nil || row == nil {
		return err
	}
	next := any(nil)
	if row["schedule"] != nil && !db.Bool(row, "disabled") {
		schedule := db.String(row, "schedule")
		timezone := "UTC"
		if row["timezone"] != nil {
			timezone = db.String(row, "timezone")
		}
		value, err := NextRun(schedule, timezone, nil)
		if err != nil {
			return err
		}
		next = db.ToText(value)
	}
	_, err = conn.ExecContext(context.Background(),
		`UPDATE tasks SET next_run_at = ?, updated_at = ? WHERE id = ?`, next, db.Now(), taskID)
	return err
}

func nextRunAt(schedule, timezone *string, disabled bool) (any, error) {
	if schedule == nil || disabled {
		return nil, nil
	}
	zone := "UTC"
	if timezone != nil {
		zone = *timezone
	}
	value, err := NextRun(*schedule, zone, nil)
	if err != nil {
		return nil, err
	}
	return db.ToText(value), nil
}

func editableFields(task TaskDTO) map[string]any {
	repo := any(nil)
	if len(task.Repos) > 0 {
		repo = task.Repos[0]
	}
	timezone := any(nil)
	if task.Schedule != nil {
		value := "UTC"
		if task.Timezone != nil {
			value = *task.Timezone
		}
		timezone = value
	}
	return map[string]any{
		"title": task.Title, "instruction": task.Instruction,
		"system_prompt": task.SystemPrompt, "repo": repo,
		"repos": db.MarshalJSON(task.Repos), "base_branch": nil,
		"model": task.Model, "timeout_minutes": task.TimeoutMinutes,
		"schedule": task.Schedule, "timezone": timezone,
	}
}

func startableExpr() string {
	placeholders := placeholdersFor(Unfinished)
	return "disabled = 0 AND (queued = 1 OR (next_run_at <= ? AND (" + statusExpr + ") NOT IN (" + placeholders + ")))"
}

func placeholdersFor(statuses []RunStatus) string {
	parts := make([]string, len(statuses))
	for i := range statuses {
		parts[i] = "?"
	}
	return strings.Join(parts, ",")
}

func boolInt(value bool) int {
	if value {
		return 1
	}
	return 0
}

func normalizeTask(row db.Row) (db.Row, error) {
	var repos []string
	if err := json.Unmarshal([]byte(db.String(row, "repos")), &repos); err != nil {
		return nil, fmt.Errorf("invalid repos: %w", err)
	}
	if repos == nil {
		repos = []string{}
	}
	row["repos"] = repos
	row["disabled"] = db.Bool(row, "disabled")
	return row, nil
}
