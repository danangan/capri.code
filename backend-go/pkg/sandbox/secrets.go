package sandbox

import (
	"strings"

	"github.com/danangan/capri/backend-go/pkg/agent"
)

// leakedSecretInCommand reports the env name whose value appears in command, so
// secrets are never passed via host argv. Names are returned (not values).
func leakedSecretInCommand(command string, secrets []agent.SecretEnv) string {
	for _, secret := range secrets {
		if secret.Value != "" && strings.Contains(command, secret.Value) {
			return secret.Name
		}
	}
	return ""
}
