package agent

// The agent's middleware: tool output limits, secret redaction and summarization, as in
// core/agent/middleware.py.

import (
	"fmt"
)

// truncateToolOutput keeps the start and end of output that's over the limit.
func truncateToolOutput(text string, maxChars int) string {
	if len(text) <= maxChars || maxChars <= 0 {
		return text
	}
	head := maxChars / 2
	tail := maxChars - head
	return fmt.Sprintf("%s\n\n[%d characters omitted. Narrow the command or request to see them, e.g. with grep, head, sed -n, or pagination.]\n\n%s",
		text[:head], len(text)-maxChars, text[len(text)-tail:])
}
