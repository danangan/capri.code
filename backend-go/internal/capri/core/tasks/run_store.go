package tasks

import (
	"context"
	"database/sql"
	"encoding/json"
	"regexp"
	"strings"

	"github.com/danangrahma/capri-backend-go/internal/capri/core"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/db"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/security"
)

var runColumns = []string{"id", "task_id", "status", "result", "started_at", "finished_at", "interruptions"}

func runSelect() string {
	return "SELECT " + strings.Join(runColumns, ", ") + " FROM runs"
}

// RunStore stores runs and their logs. TaskService decides when they start and end, and
// what they log.
type RunStore struct {
	*db.BaseStore
}

func NewRunStore(path string) (*RunStore, error) {
	store, err := db.NewBaseStore(path)
	if err != nil {
		return nil, err
	}
	return &RunStore{BaseStore: store}, nil
}

// CreateRun adds a running one, and returns its ID. It fails if the task already has an
// unfinished one.
func (s *RunStore) CreateRun(taskID string) (string, error) {
	runID := db.UUID()
	_, err := s.Engine.DB.ExecContext(context.Background(),
		`INSERT INTO runs (id, task_id, status, started_at) VALUES (?, ?, ?, ?)`,
		runID, taskID, string(RunRunning), db.Now())
	return runID, err
}

func (s *RunStore) GetRun(runID string) (db.Row, error) {
	rows, err := s.QueryRows(context.Background(), runSelect()+" WHERE id = ?", runID)
	if err != nil || len(rows) == 0 {
		return nil, err
	}
	return rows[0], nil
}

// ListRuns returns a page of runs and the total. It filters by status and sorts by start
// date.
func (s *RunStore) ListRuns(
	taskID string,
	limit, offset int,
	status *RunStatus,
	order string,
) (db.Page[db.Row], error) {
	query := `SELECT id, status, result, started_at, finished_at FROM runs WHERE task_id = ?`
	args := []any{taskID}
	if status != nil {
		query += " AND status = ?"
		args = append(args, string(*status))
	}
	direction := "DESC"
	if order == "asc" {
		direction = "ASC"
	}
	page, err := s.GetPage(context.Background(), query, args, "started_at "+direction+", rowid "+direction, limit, offset)
	if err != nil {
		return page, err
	}
	for _, run := range page.Items {
		result, _ := run["result"].(string)
		run["pr_url"] = findPRURL(result)
		run["results"] = findResults(result)
	}
	return page, nil
}

// ListUnfinishedRuns is oldest first.
func (s *RunStore) ListUnfinishedRuns() ([]db.Row, error) {
	placeholders := placeholdersFor(Unfinished)
	args := make([]any, 0, len(Unfinished))
	for _, status := range Unfinished {
		args = append(args, string(status))
	}
	return s.QueryRows(context.Background(),
		runSelect()+" WHERE status IN ("+placeholders+") ORDER BY rowid", args...)
}

// UpdateRun returns false if it doesn't exist, or its status isn't one of ifStatus.
func (s *RunStore) UpdateRun(
	runID string,
	status RunStatus,
	result *string,
	finishedAt *string,
	ifStatus []RunStatus,
) (bool, error) {
	query := `UPDATE runs SET status = ?, result = ?, finished_at = ?, history = NULL WHERE id = ?`
	args := []any{string(status), result, finishedAt, runID}
	if ifStatus != nil {
		query += " AND status IN (" + placeholdersFor(ifStatus) + ")"
		for _, value := range ifStatus {
			args = append(args, string(value))
		}
	}
	statement, err := s.Engine.DB.ExecContext(context.Background(), query, args...)
	if err != nil {
		return false, err
	}
	return db.RowsChanged(statement) > 0, nil
}

// InterruptRun marks a running one as interrupted. It returns false if it isn't running.
func (s *RunStore) InterruptRun(runID string) (bool, error) {
	result, err := s.Engine.DB.ExecContext(context.Background(),
		`UPDATE runs SET status = ?, interruptions = interruptions + 1 WHERE id = ? AND status = ?`,
		string(RunInterrupted), runID, string(RunRunning))
	if err != nil {
		return false, err
	}
	return db.RowsChanged(result) > 0, nil
}

// ResumeRun marks an interrupted one as running. It returns false if it isn't
// interrupted.
func (s *RunStore) ResumeRun(runID string) (bool, error) {
	result, err := s.Engine.DB.ExecContext(context.Background(),
		`UPDATE runs SET status = ? WHERE id = ? AND status = ?`,
		string(RunRunning), runID, string(RunInterrupted))
	if err != nil {
		return false, err
	}
	return db.RowsChanged(result) > 0, nil
}

// SaveHistory only writes while it's unfinished.
func (s *RunStore) SaveHistory(runID string, history []core.ChatMessage) error {
	placeholders := placeholdersFor(Unfinished)
	args := []any{db.MarshalJSON(history), runID}
	for _, status := range Unfinished {
		args = append(args, string(status))
	}
	_, err := s.Engine.DB.ExecContext(context.Background(),
		`UPDATE runs SET history = ? WHERE id = ? AND status IN (`+placeholders+`)`, args...)
	return err
}

func (s *RunStore) GetHistory(runID string) ([]core.ChatMessage, error) {
	var text sql.NullString
	err := s.Engine.DB.QueryRowContext(context.Background(),
		`SELECT history FROM runs WHERE id = ?`, runID).Scan(&text)
	if err != nil {
		if err == sql.ErrNoRows {
			return nil, nil
		}
		return nil, err
	}
	if !text.Valid || text.String == "" {
		return nil, nil
	}
	var history []core.ChatMessage
	if err := json.Unmarshal([]byte(text.String), &history); err != nil {
		return nil, err
	}
	return history, nil
}

// DeleteRun also deletes its logs.
func (s *RunStore) DeleteRun(runID string) error {
	return s.Session(context.Background(), func(conn *sql.Conn) error {
		if _, err := conn.ExecContext(context.Background(),
			`DELETE FROM logs WHERE run_id = ?`, runID); err != nil {
			return err
		}
		_, err := conn.ExecContext(context.Background(), `DELETE FROM runs WHERE id = ?`, runID)
		return err
	})
}

func (s *RunStore) IsCancelling(runID string) (bool, error) {
	var found string
	err := s.Engine.DB.QueryRowContext(context.Background(),
		`SELECT id FROM runs WHERE id = ? AND status = ?`, runID, string(RunCancelling)).Scan(&found)
	if err == sql.ErrNoRows {
		return false, nil
	}
	return err == nil, err
}

func (s *RunStore) AddLog(runID string, log map[string]any) error {
	redacted, _ := security.RedactLog(log).(map[string]any)
	if redacted == nil {
		redacted = log
	}
	redacted["created_at"] = db.Now()
	_, err := s.Engine.DB.ExecContext(context.Background(),
		`INSERT INTO logs (run_id, log) VALUES (?, ?)`, runID, db.MarshalJSON(redacted))
	return err
}

// GetLogs returns the logs whose seq is greater than after, oldest first.
func (s *RunStore) GetLogs(runID string, after int) ([]map[string]any, error) {
	rows, err := s.Engine.DB.QueryContext(context.Background(),
		`SELECT id, log FROM logs WHERE run_id = ? AND id > ? ORDER BY id`, runID, after)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	logs := []map[string]any{}
	for rows.Next() {
		var id int
		var text string
		if err := rows.Scan(&id, &text); err != nil {
			return nil, err
		}
		var log map[string]any
		if err := json.Unmarshal([]byte(text), &log); err != nil {
			continue
		}
		log["seq"] = id
		logs = append(logs, log)
	}
	return logs, rows.Err()
}

var prURLPattern = regexp.MustCompile(`https://github\.com/[\w.-]+/[\w.-]+/pull/\d+`)

// findPRURL is the pull request the agent reported, if any.
func findPRURL(result string) any {
	if result == "" {
		return nil
	}
	match := prURLPattern.FindString(result)
	if match == "" {
		return nil
	}
	return match
}

var resultsBlock = regexp.MustCompile("(?s)```results\\s*\\n(.*?)```")

// findResults is the generic outcomes the agent reported in a ```results block. Each
// has a title and value. It returns [] when absent or malformed.
func findResults(result string) []map[string]any {
	out := []map[string]any{}
	if result == "" {
		return out
	}
	match := resultsBlock.FindStringSubmatch(result)
	if match == nil {
		return out
	}
	var data []any
	if err := json.Unmarshal([]byte(match[1]), &data); err != nil {
		return out
	}
	for _, item := range data {
		object, ok := item.(map[string]any)
		if !ok {
			continue
		}
		title, hasTitle := object["title"]
		value, hasValue := object["value"]
		if hasTitle && hasValue {
			out = append(out, map[string]any{"title": toString(title), "value": toString(value)})
		}
	}
	return out
}

func toString(value any) string {
	switch typed := value.(type) {
	case string:
		return typed
	default:
		data, err := json.Marshal(value)
		if err != nil {
			return ""
		}
		if len(data) >= 2 && data[0] == '"' {
			var text string
			if json.Unmarshal(data, &text) == nil {
				return text
			}
		}
		return string(data)
	}
}
