package api_integration

import (
	"errors"

	"github.com/danangan/capri/backend-go/pkg/db"
)

type ApiIntegrationNotFoundError struct{}

func (e *ApiIntegrationNotFoundError) Error() string { return "API integration not found" }

type ApiIntegrationService struct {
	Store *ApiIntegrationStore
}

func NewApiIntegrationService(store *ApiIntegrationStore) *ApiIntegrationService {
	return &ApiIntegrationService{Store: store}
}

// ListIntegrations is sorted by name, without their secrets.
func (s *ApiIntegrationService) ListIntegrations() ([]ApiIntegrationRow, error) {
	return s.Store.ListIntegrations()
}

// ListForAgent has their secrets, for the agent's tools.
func (s *ApiIntegrationService) ListForAgent() ([]ApiIntegration, error) {
	return s.Store.ListWithSecrets()
}

func (s *ApiIntegrationService) Create(integration NewApiIntegration) (*ApiIntegrationRow, error) {
	return s.Store.Create(integration)
}

func (s *ApiIntegrationService) Delete(integrationID string) error {
	err := s.Store.Delete(integrationID)
	if errors.Is(err, db.ErrNotFound) {
		return &ApiIntegrationNotFoundError{}
	}
	return err
}
