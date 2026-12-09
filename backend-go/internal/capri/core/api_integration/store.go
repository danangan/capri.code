package api_integration

import (
	"context"
	"log"
	"strings"

	"github.com/danangrahma/capri-backend-go/internal/capri/core/db"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/security"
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
func (s *ApiIntegrationStore) ListIntegrations() ([]db.Row, error) {
	rows, err := s.QueryRows(context.Background(), `
		SELECT id, name, description, auth_method, base_url, created_at, updated_at
		FROM api_integrations ORDER BY name`)
	if err != nil {
		return nil, err
	}
	if rows == nil {
		rows = []db.Row{}
	}
	return rows, nil
}

// ListWithSecrets is sorted by name. It leaves out those whose secret can't be
// decrypted.
func (s *ApiIntegrationStore) ListWithSecrets() ([]ApiIntegration, error) {
	rows, err := s.QueryRows(context.Background(), `
		SELECT name, description, auth_method, base_url, secret
		FROM api_integrations ORDER BY name`)
	if err != nil {
		return nil, err
	}
	integrations := []ApiIntegration{}
	for _, row := range rows {
		secret, err := s.cipher.Decrypt(db.String(row, "secret"))
		if err != nil {
			log.Printf("Could not decrypt %s, add it again", db.String(row, "name"))
			continue
		}
		integrations = append(integrations, ApiIntegration{
			Name:        db.String(row, "name"),
			Description: db.String(row, "description"),
			AuthMethod:  db.String(row, "auth_method"),
			BaseURL:     db.String(row, "base_url"),
			Secret:      secret,
		})
	}
	return integrations, nil
}

func (s *ApiIntegrationStore) Create(integration NewApiIntegration) (db.Row, error) {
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
	_, err = s.Engine.DB.ExecContext(context.Background(), `
		INSERT INTO api_integrations
			(id, name, description, auth_method, base_url, secret, created_at, updated_at)
		VALUES (?, ?, ?, ?, ?, ?, ?, ?)`,
		row.ID, row.Name, row.Description, row.AuthMethod, row.BaseURL, row.Secret, row.CreatedAt, row.UpdatedAt,
	)
	if err != nil {
		if strings.Contains(err.Error(), "UNIQUE constraint failed") {
			return nil, &DuplicateNameError{}
		}
		return nil, err
	}
	return db.Row{
		"id": row.ID, "name": row.Name, "description": row.Description,
		"auth_method": row.AuthMethod, "base_url": row.BaseURL,
		"created_at": row.CreatedAt, "updated_at": row.UpdatedAt,
	}, nil
}

func (s *ApiIntegrationStore) Delete(integrationID string) (bool, error) {
	result, err := s.Engine.DB.ExecContext(context.Background(),
		`DELETE FROM api_integrations WHERE id = ?`, integrationID)
	if err != nil {
		return false, err
	}
	return db.RowsChanged(result) > 0, nil
}
