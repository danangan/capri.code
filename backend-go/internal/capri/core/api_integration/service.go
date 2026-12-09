package api_integration

import "github.com/danangrahma/capri-backend-go/internal/capri/core/db"

type ApiIntegrationNotFoundError struct{}

func (e *ApiIntegrationNotFoundError) Error() string { return "API integration not found" }

type ApiIntegrationService struct {
	Store *ApiIntegrationStore
}

func NewApiIntegrationService(store *ApiIntegrationStore) *ApiIntegrationService {
	return &ApiIntegrationService{Store: store}
}

// ListIntegrations is sorted by name, without their secrets.
func (s *ApiIntegrationService) ListIntegrations() ([]db.Row, error) {
	return s.Store.ListIntegrations()
}

// ListForAgent has their secrets, for the agent's tools.
func (s *ApiIntegrationService) ListForAgent() ([]ApiIntegration, error) {
	return s.Store.ListWithSecrets()
}

func (s *ApiIntegrationService) Create(integration NewApiIntegration) (db.Row, error) {
	return s.Store.Create(integration)
}

func (s *ApiIntegrationService) Delete(integrationID string) error {
	deleted, err := s.Store.Delete(integrationID)
	if err != nil {
		return err
	}
	if !deleted {
		return &ApiIntegrationNotFoundError{}
	}
	return nil
}
