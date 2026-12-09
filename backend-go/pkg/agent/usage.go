package agent

import "github.com/danangan/capri/backend-go/pkg/llm"

// TokenUsage counts the tokens of an agent's model calls, including summaries.
type TokenUsage struct {
	InputTokens  int
	OutputTokens int
	// ContextTokens is the conversation's size at the last call: its input and output.
	ContextTokens int
}

func (u *TokenUsage) add(usage llm.Usage) {
	u.InputTokens += usage.InputTokens
	u.OutputTokens += usage.OutputTokens
}

// Since is what was used after earlier, with the latest context size.
func (u TokenUsage) Since(earlier TokenUsage) TokenUsage {
	return TokenUsage{
		InputTokens:   u.InputTokens - earlier.InputTokens,
		OutputTokens:  u.OutputTokens - earlier.OutputTokens,
		ContextTokens: u.ContextTokens,
	}
}
