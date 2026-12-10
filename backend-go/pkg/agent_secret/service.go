package agent_secret

import (
	"log/slog"
	"regexp"

	"github.com/danangan/capri/backend-go/pkg/agent"
)

// ShellName is a name a shell sets: a letter or an underscore, then letters, digits and
// underscores. The API takes a wider one, which an import or an older version may have
// saved.
var ShellName = regexp.MustCompile(`^[A-Za-z_][A-Za-z0-9_]{0,127}$`)

// AgentSecretNotFoundError means the secret doesn't exist.
type AgentSecretNotFoundError struct{}

func (e *AgentSecretNotFoundError) Error() string { return "secret not found" }

// AgentSecretService reads and changes the agent's secrets.
type AgentSecretService struct {
	Store *AgentSecretStore
}

func NewAgentSecretService(store *AgentSecretStore) *AgentSecretService {
	return &AgentSecretService{Store: store}
}

// ListSecrets is sorted by name, without their values.
func (s *AgentSecretService) ListSecrets() ([]AgentSecretRow, error) {
	return s.Store.ListSecrets()
}

// Environment is the secrets as the agent's sandbox gets them, with their values. A
// name the shell can't set is left out, with a log line.
func (s *AgentSecretService) Environment() ([]agent.SecretEnv, error) {
	secrets, err := s.Store.ListWithValues()
	if err != nil {
		return nil, err
	}
	environment := make([]agent.SecretEnv, 0, len(secrets))
	for _, secret := range secrets {
		if !ShellName.MatchString(secret.Name) {
			slog.Warn("Leaving out a secret, since a shell can't set that name", "secret", secret.Name)
			continue
		}
		environment = append(environment, agent.SecretEnv{Name: secret.Name, Value: secret.Value})
	}
	return environment, nil
}

func (s *AgentSecretService) Create(secret NewAgentSecret) (*AgentSecretRow, error) {
	return s.Store.Create(secret)
}

func (s *AgentSecretService) Update(secretID string, update AgentSecretUpdate) (*AgentSecretRow, error) {
	updated, err := s.Store.Update(secretID, update)
	if err != nil {
		return nil, err
	}
	if updated == nil {
		return nil, &AgentSecretNotFoundError{}
	}
	return updated, nil
}

func (s *AgentSecretService) Delete(secretID string) error {
	deleted, err := s.Store.Delete(secretID)
	if err != nil {
		return err
	}
	if !deleted {
		return &AgentSecretNotFoundError{}
	}
	return nil
}
