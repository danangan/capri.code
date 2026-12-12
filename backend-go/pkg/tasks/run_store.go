package tasks

import (
	"context"
	"encoding/json"
	"regexp"
	"strings"

	"gorm.io/gorm"

	"github.com/danangan/capri/backend-go/pkg/db"
	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/security"
)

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
func (s *RunStore) CreateRun(taskID string, model *string) (string, error) {
	run := Run{ID: db.UUID(), TaskID: taskID, Model: model, Status: RunRunning, StartedAt: db.Now()}
	return run.ID, s.DB.Omit("history", "interruptions").Create(&run).Error
}

// GetRun returns nil if it doesn't exist.
func (s *RunStore) GetRun(ctx context.Context, runID string) (*Run, error) {
	var run Run
	return db.Found(&run, s.DB.WithContext(ctx).Omit("history").Take(&run, "id = ?", runID).Error)
}

// ListRuns returns a page of runs and the total. It filters by status and sorts by start
// date.
func (s *RunStore) ListRuns(
	ctx context.Context,
	taskID string,
	limit, offset int,
	status *RunStatus,
	order string,
) (db.Page[RunSummary], error) {
	query := s.DB.WithContext(ctx).Model(&Run{}).Select("id", "status", "result", "started_at", "finished_at",
		"model", "input_tokens", "output_tokens", "context_tokens").
		Where("task_id = ?", taskID)
	if status != nil {
		query = query.Where("status = ?", *status)
	}
	direction := "DESC"
	if order == "asc" {
		direction = "ASC"
	}
	page, err := db.GetPage[RunSummary](query, "started_at "+direction+", rowid "+direction, limit, offset)
	for i, run := range page.Items {
		page.Items[i] = withResultSummary(run)
	}
	return page, err
}

// ListEarlierRuns returns the task's runs other than currentID, newest first, up to
// limit, without their history. A status of nil lists every status.
func (s *RunStore) ListEarlierRuns(
	ctx context.Context,
	taskID, currentID string,
	limit int,
	status *RunStatus,
) ([]RunSummary, error) {
	query := s.DB.WithContext(ctx).Model(&Run{}).
		Select("id", "status", "result", "started_at", "finished_at",
			"model", "input_tokens", "output_tokens", "context_tokens").
		Where("task_id = ? AND id <> ?", taskID, currentID)
	if status != nil {
		query = query.Where("status = ?", *status)
	}
	runs := []RunSummary{}
	err := query.Order("started_at DESC, rowid DESC").Limit(limit).Find(&runs).Error
	for i, run := range runs {
		runs[i] = withResultSummary(run)
	}
	return runs, err
}

// ListUnfinishedRuns is oldest first.
func (s *RunStore) ListUnfinishedRuns() ([]Run, error) {
	runs := []Run{}
	err := s.DB.Omit("history").Where("status IN ?", Unfinished).Order("rowid").Find(&runs).Error
	return runs, err
}

// UpdateRun returns false if it doesn't exist, or its status isn't one of ifStatus.
func (s *RunStore) UpdateRun(
	runID string,
	status RunStatus,
	result *string,
	finishedAt *string,
	ifStatus []RunStatus,
) (bool, error) {
	query := s.DB.Model(&Run{}).Where("id = ?", runID)
	if ifStatus != nil {
		query = query.Where("status IN ?", ifStatus)
	}
	updated := query.Updates(map[string]any{
		"status": status, "result": result, "finished_at": finishedAt, "history": nil,
	})
	return updated.RowsAffected > 0, updated.Error
}

// InterruptRun marks a running one as interrupted. It returns false if it isn't running.
func (s *RunStore) InterruptRun(runID string) (bool, error) {
	result := s.DB.Model(&Run{}).Where("id = ? AND status = ?", runID, RunRunning).Updates(map[string]any{
		"status": RunInterrupted, "interruptions": gorm.Expr("interruptions + 1"),
	})
	return result.RowsAffected > 0, result.Error
}

// ResumeRun marks an interrupted one as running. It returns false if it isn't
// interrupted.
func (s *RunStore) ResumeRun(runID string) (bool, error) {
	result := s.DB.Model(&Run{}).Where("id = ? AND status = ?", runID, RunInterrupted).
		Update("status", RunRunning)
	return result.RowsAffected > 0, result.Error
}

// SaveHistory only writes while it's unfinished.
func (s *RunStore) SaveHistory(runID string, history []llm.ChatMessage) error {
	return s.DB.Model(&Run{}).Where("id = ? AND status IN ?", runID, Unfinished).
		Update("history", db.MarshalJSON(history)).Error
}

// GetHistory returns nil if the run doesn't exist or has no history.
func (s *RunStore) GetHistory(ctx context.Context, runID string) ([]llm.ChatMessage, error) {
	var run Run
	found, err := db.Found(&run, s.DB.WithContext(ctx).Select("history").Take(&run, "id = ?", runID).Error)
	if err != nil || found == nil || run.History == nil || *run.History == "" {
		return nil, err
	}
	var history []llm.ChatMessage
	if err := json.Unmarshal([]byte(*run.History), &history); err != nil {
		return nil, err
	}
	return history, nil
}

// DeleteRun also deletes its logs.
func (s *RunStore) DeleteRun(runID string) error {
	return s.Session(context.Background(), func(tx *gorm.DB) error {
		if err := tx.Delete(&Log{}, "run_id = ?", runID).Error; err != nil {
			return err
		}
		return tx.Delete(&Run{}, "id = ?", runID).Error
	})
}

// AddUsage adds model calls' tokens. A context of 0 keeps the saved one.
func (s *RunStore) AddUsage(runID string, inputTokens, outputTokens, contextTokens int) error {
	values := map[string]any{
		"input_tokens":  gorm.Expr("input_tokens + ?", inputTokens),
		"output_tokens": gorm.Expr("output_tokens + ?", outputTokens),
	}
	if contextTokens > 0 {
		values["context_tokens"] = contextTokens
	}
	return s.DB.Model(&Run{}).Where("id = ?", runID).Updates(values).Error
}

func (s *RunStore) IsCancelling(runID string) (bool, error) {
	var count int64
	err := s.DB.Model(&Run{}).Where("id = ? AND status = ?", runID, RunCancelling).Count(&count).Error
	return count > 0, err
}

func (s *RunStore) AddLog(runID string, log map[string]any) error {
	redacted, _ := security.RedactLog(log).(map[string]any)
	if redacted == nil {
		redacted = log
	}
	redacted["created_at"] = db.Now()
	return s.DB.Create(&Log{RunID: runID, Log: db.MarshalJSON(redacted)}).Error
}

// GetRunSummary returns the run as a task's run list shows it, or nil if it doesn't
// exist.
func (s *RunStore) GetRunSummary(ctx context.Context, runID string) (*RunSummary, error) {
	var summary RunSummary
	found, err := db.Found(&summary, s.DB.WithContext(ctx).Model(&Run{}).
		Select("id", "status", "result", "started_at", "finished_at",
			"model", "input_tokens", "output_tokens", "context_tokens").
		Take(&summary, "id = ?", runID).Error)
	if err != nil || found == nil {
		return nil, err
	}
	summarized := withResultSummary(summary)
	return &summarized, nil
}

// GetLogPage returns a page of the run's logs and their total, oldest first unless order
// is "desc". It leaves out logs that aren't valid JSON, so a page can be shorter than its
// limit when the run has any. When search isn't empty, it keeps only logs whose JSON
// contains that text, ignoring case.
func (s *RunStore) GetLogPage(
	ctx context.Context,
	runID string,
	limit, offset int,
	order, search string,
) (db.Page[map[string]any], error) {
	direction := "ASC"
	if order == "desc" {
		direction = "DESC"
	}
	query := s.DB.WithContext(ctx).Model(&Log{}).Where("run_id = ?", runID)
	trimmed := strings.TrimSpace(search)
	if trimmed != "" {
		query = query.Where("instr(lower(log), lower(?)) > 0", trimmed)
	}
	rows, err := db.GetPage[Log](query, "id "+direction, limit, offset)
	page := db.Page[map[string]any]{Items: []map[string]any{}, Total: rows.Total}
	if err != nil {
		return page, err
	}
	for _, row := range rows.Items {
		if log, ok := toLog(row); ok {
			page.Items = append(page.Items, log)
		}
	}
	return page, nil
}

// SearchLogs returns logs whose JSON contains text, ignoring case, oldest first. It
// leaves out logs that are not valid JSON. An empty text matches no logs.
func (s *RunStore) SearchLogs(ctx context.Context, runID string, text string, limit, offset int) (db.Page[map[string]any], error) {
	page := db.Page[map[string]any]{Items: []map[string]any{}, Total: 0}
	trimmed := strings.TrimSpace(text)
	if trimmed == "" {
		return page, nil
	}
	query := s.DB.WithContext(ctx).Model(&Log{}).Where("run_id = ?", runID).Where("instr(lower(log), lower(?)) > 0", trimmed)
	rows, err := db.GetPage[Log](query, "id ASC", limit, offset)
	page.Total = rows.Total
	if err != nil {
		return page, err
	}
	for _, row := range rows.Items {
		if log, ok := toLog(row); ok {
			page.Items = append(page.Items, log)
		}
	}
	return page, nil
}

// GetLatestLog returns the run's newest log, or nil if it has none. The activity tab
// polls it instead of the whole log, which a long run makes large.
func (s *RunStore) GetLatestLog(ctx context.Context, runID string) (map[string]any, error) {
	var row Log
	found, err := db.Found(&row, s.DB.WithContext(ctx).Order("id DESC").Take(&row, "run_id = ?", runID).Error)
	if err != nil || found == nil {
		return nil, err
	}
	log, _ := toLog(row)
	return log, nil
}

// toLog is a row as the API returns it, with its seq. It's false if the row isn't valid
// JSON.
func toLog(row Log) (map[string]any, bool) {
	var log map[string]any
	if err := json.Unmarshal([]byte(row.Log), &log); err != nil {
		return nil, false
	}
	log["seq"] = row.ID
	return log, true
}

// withResultSummary fills a run's summary with what its result reports.
func withResultSummary(summary RunSummary) RunSummary {
	result := ""
	if summary.Result != nil {
		result = *summary.Result
	}
	summary.PRURL = findPRURL(result)
	summary.Results = findResults(result)
	return summary
}

var prURLPattern = regexp.MustCompile(`https://github\.com/[\w.-]+/[\w.-]+/pull/\d+`)

// findPRURL is the pull request the agent reported, if any.
func findPRURL(result string) *string {
	match := prURLPattern.FindString(result)
	if match == "" {
		return nil
	}
	return &match
}

var resultsBlock = regexp.MustCompile("(?s)```results\\s*\\n(.*?)```")

// findResults is the generic outcomes the agent reported in a ```results block. Each
// has a title and value. It returns [] when absent or malformed.
func findResults(result string) []RunResult {
	out := []RunResult{}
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
			out = append(out, RunResult{Title: toString(title), Value: toString(value)})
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
