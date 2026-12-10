package api_integration

import (
	"log/slog"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/db"
	"github.com/danangan/capri/backend-go/pkg/security"
)

type DuplicateNameError struct{}

func (e *DuplicateNameError) Error() string { return "another API integration has this name" }

// ApiIntegrationStore stores the user's API integrations, with their secrets encrypted.
type ApiIntegrationStore struct {
	*db.BaseStore
	cipher *security.SecretCipher
}

func NewApiIntegrationStore(path string, cipher *security.SecretCipher) (*ApiIntegrationStore, error) {
	store, err := db.NewBaseStore(path)
	if err != nil {
		return nil, err
	}
	return &ApiIntegrationStore{BaseStore: store, cipher: cipher}, nil
}

// ListIntegrations is sorted by name, without their secrets.
func (s *ApiIntegrationStore) ListIntegrations() ([]ApiIntegrationRow, error) {
	integrations := []ApiIntegrationRow{}
	err := s.DB.Omit("secret").Order("name").Find(&integrations).Error
	return integrations, err
}

// ListWithSecrets is sorted by name. It leaves out those whose secret can't be
// decrypted.
func (s *ApiIntegrationStore) ListWithSecrets() ([]ApiIntegration, error) {
	var rows []ApiIntegrationRow
	if err := s.DB.Order("name").Find(&rows).Error; err != nil {
		return nil, err
	}
	integrations := []ApiIntegration{}
	for _, row := range rows {
		secret, err := s.cipher.Decrypt(row.Secret)
		if err != nil {
			slog.Warn("Could not decrypt an API integration, add it again", "integration", row.Name)
			continue
		}
		integrations = append(integrations, ApiIntegration{
			Name:        row.Name,
			Description: row.Description,
			AuthMethod:  row.AuthMethod,
			BaseURL:     row.BaseURL,
			Secret:      secret,
		})
	}
	return integrations, nil
}

func (s *ApiIntegrationStore) Create(integration NewApiIntegration) (*ApiIntegrationRow, error) {
	time := db.Now()
	secret, err := s.cipher.Encrypt(integration.Secret)
	if err != nil {
		return nil, err
	}
	row := ApiIntegrationRow{
		ID:          db.UUID(),
		Name:        integration.Name,
		Description: integration.Description,
		AuthMethod:  integration.AuthMethod,
		BaseURL:     integration.BaseURL,
		Secret:      secret,
		CreatedAt:   time,
		UpdatedAt:   time,
	}
	if err := s.DB.Create(&row).Error; err != nil {
		if strings.Contains(err.Error(), "UNIQUE constraint failed") {
			return nil, &DuplicateNameError{}
		}
		return nil, err
	}
	return &row, nil
}

func (s *ApiIntegrationStore) Delete(integrationID string) (bool, error) {
	result := s.DB.Delete(&ApiIntegrationRow{}, "id = ?", integrationID)
	return result.RowsAffected > 0, result.Error
}
