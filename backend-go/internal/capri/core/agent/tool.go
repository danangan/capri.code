package agent

import (
	"context"

	"github.com/danangrahma/capri-backend-go/internal/capri/core"
)

// ToolBinding is one tool the agent can call: its schema and its implementation.
type ToolBinding struct {
	Definition  core.Tool
	Run         func(ctx context.Context, agentContext *AgentContext, args map[string]any) (string, error)
	Integration bool
}
