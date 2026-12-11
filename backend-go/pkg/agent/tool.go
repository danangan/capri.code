package agent

import (
	"context"

	"github.com/danangan/capri/backend-go/pkg/llm"
)

// ToolBinding is one tool the agent can call: its schema and its implementation.
type ToolBinding struct {
	Definition  llm.Tool
	Run         func(ctx context.Context, agentContext *AgentContext, args map[string]any) (string, error)
	Integration bool
	// NeedsConfirmation asks the user before running it. The agent's Confirm callback
	// decides; when there is none, the tool runs.
	NeedsConfirmation bool
}
