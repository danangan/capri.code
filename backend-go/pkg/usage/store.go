package usage

import (
	"time"

	"github.com/danangan/capri/backend-go/pkg/db"
)

// Store reads the tokens the runs and the chats used. It's read-only.
type Store struct {
	*db.BaseStore
}

func NewStore(path string) (*Store, error) {
	store, err := db.NewBaseStore(path)
	if err != nil {
		return nil, err
	}
	return &Store{BaseStore: store}, nil
}

// dayOf is the UTC day a saved date is in, as YYYY-MM-DD. Every format the app saves
// starts with it, so this also reads the column's index.
func dayOf(column string) string {
	return "substr(" + column + ", 1, 10)"
}

// dayText is a day as YYYY-MM-DD. The app saves UTC dates, so the days are UTC days.
func dayText(day time.Time) string {
	return day.UTC().Format("2006-01-02")
}

// DayTotals is each day's tokens, keyed by YYYY-MM-DD, from the first of the last days to
// the last. A day with nothing in it has no entry.
func (s *Store) DayTotals(last time.Time, days int) (map[string]DayUsage, error) {
	totals := map[string]DayUsage{}
	from, to := dayText(last.AddDate(0, 0, -(days-1))), dayText(last)
	// A run's usage is saved while it runs, and a chat's is its replies' and its title's,
	// saved as they go, so each one counts on the day it started.
	for _, source := range []struct {
		table, column string
		tasks         bool
	}{
		{"runs", "started_at", true},
		{"chats", "created_at", false},
	} {
		var found []DayUsage
		err := s.DB.Table(source.table).
			Select(dayOf(source.column)+" AS date, SUM(input_tokens) AS input_tokens, "+
				"SUM(output_tokens) AS output_tokens").
			Where(dayOf(source.column)+" BETWEEN ? AND ?", from, to).
			Group("date").Order("date").Scan(&found).Error
		if err != nil {
			return nil, err
		}
		for _, day := range found {
			sum := totals[day.Date]
			sum.Date = day.Date
			sum.InputTokens += day.InputTokens
			sum.OutputTokens += day.OutputTokens
			if source.tasks {
				sum.TaskTokens += day.TotalTokens()
				sum.TaskInputTokens += day.InputTokens
				sum.TaskOutputTokens += day.OutputTokens
			} else {
				sum.ChatTokens += day.TotalTokens()
				sum.ChatInputTokens += day.InputTokens
				sum.ChatOutputTokens += day.OutputTokens
			}
			totals[day.Date] = sum
		}
	}
	return totals, nil
}

// TotalTokens is every token used so far, whatever the day.
func (s *Store) TotalTokens() (int, error) {
	var total int
	for _, table := range []string{"runs", "chats"} {
		var sum struct{ Tokens int }
		err := s.DB.Table(table).
			Select("COALESCE(SUM(input_tokens), 0) + COALESCE(SUM(output_tokens), 0) AS tokens").
			Scan(&sum).Error
		if err != nil {
			return 0, err
		}
		total += sum.Tokens
	}
	return total, nil
}
