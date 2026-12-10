package tools

import (
	"context"
	"encoding/json"

	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/llm"
)

// ListSecrets returns the names and descriptions of the secrets the user saved, and
// whether each is set in this run's environment. It never returns a value.
func ListSecrets() agent.ToolBinding {
	return agent.ToolBinding{
		Definition: llm.Tool{
			Type: "function",
			Function: llm.ToolFunction{
				Name:        "list_secrets",
				Description: "List the secrets the user saved in Settings: each secret's name (the environment variable), its description, and whether it is set in this run's environment. Values are never returned. Use the name as an environment variable in commands (for example $OPENAI_API_KEY) instead of asking the user for the value.",
				Parameters:  map[string]any{"type": "object", "properties": map[string]any{}},
			},
		},
		Run: func(ctx context.Context, toolContext *agent.AgentContext, args map[string]any) (string, error) {
			list := make([]map[string]any, 0, len(toolContext.SecretMetas))
			for _, secret := range toolContext.SecretMetas {
				list = append(list, map[string]any{
					"name":        secret.Name,
					"description": secret.Description,
					"set_in_env":  secret.SetInEnv,
				})
			}
			data, err := json.Marshal(list)
			if err != nil {
				return "", err
			}
			return string(data), nil
		},
	}
}

// CreateSecretTools returns the secret-discovery tool only when there are saved secrets.
func CreateSecretTools(metas []agent.SecretMeta) []agent.ToolBinding {
	if len(metas) == 0 {
		return nil
	}
	return []agent.ToolBinding{ListSecrets()}
}
