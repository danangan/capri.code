package agent_secret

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

// ListForSandbox has the secrets' values, for the environment the agent's commands
// run in.
func (s *AgentSecretService) ListForSandbox() ([]NewAgentSecret, error) {
	return s.Store.ListWithValues()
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
