// Package usage adds up the tokens the tasks' runs and the chats' replies used, per day
// in a date range.
package usage

// Days are the ranges the Usage page offers. Automated summaries use the month.
const (
	Days7   = 7
	Days14  = 14
	Days30  = 30
	MaxDays = Days30
)

// A day's tokens, from its runs and from its chats.
type DayUsage struct {
	// The day in UTC, as YYYY-MM-DD.
	Date         string `json:"date"`
	InputTokens  int    `json:"input_tokens"`
	OutputTokens int    `json:"output_tokens"`
	// The same tokens, split by where they were used.
	TaskTokens       int `json:"task_tokens" gorm:"-"`
	ChatTokens       int `json:"chat_tokens" gorm:"-"`
	TaskInputTokens  int `json:"task_input_tokens" gorm:"-"`
	TaskOutputTokens int `json:"task_output_tokens" gorm:"-"`
	ChatInputTokens  int `json:"chat_input_tokens" gorm:"-"`
	ChatOutputTokens int `json:"chat_output_tokens" gorm:"-"`
}

// TotalTokens is what the bar chart and the total count: the tokens that came in, plus
// the ones that went out.
func (d DayUsage) TotalTokens() int { return d.InputTokens + d.OutputTokens }

// Usage is the range's days, oldest first, including the ones with nothing in them, and
// the range's total. TotalTokens is every token used so far, whatever the range.
type Usage struct {
	Days        []DayUsage `json:"days"`
	TotalTokens int        `json:"total_tokens"`
}
