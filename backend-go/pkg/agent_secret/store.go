package agent_secret

import (
	"log/slog"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/db"
	"github.com/danangan/capri/backend-go/pkg/security"
)

// DuplicateNameError means another secret already has the name.
type DuplicateNameError struct{}

func (e *DuplicateNameError) Error() string { return "another secret has this name" }

// AgentSecretStore stores the secrets the sandbox gets as environment variables, with
// their values encrypted.
type AgentSecretStore struct {
	*db.BaseStore
	cipher *security.SecretCipher
}

func NewAgentSecretStore(path string, cipher *security.SecretCipher) (*AgentSecretStore, error) {
	store, err := db.NewBaseStore(path)
	if err != nil {
		return nil, err
	}
	return &AgentSecretStore{BaseStore: store, cipher: cipher}, nil
}

// ListSecrets is sorted by name, without their values.
func (s *AgentSecretStore) ListSecrets() ([]AgentSecretRow, error) {
	secrets := []AgentSecretRow{}
	err := s.DB.Omit("value").Order("name").Find(&secrets).Error
	return secrets, err
}

func (s *AgentSecretStore) GetSecret(secretID string) (*AgentSecretRow, error) {
	var row AgentSecretRow
	found, err := db.Found(&row, s.DB.Omit("value").Take(&row, "id = ?", secretID).Error)
	return found, err
}

func (s *AgentSecretStore) Create(secret NewAgentSecret) (*AgentSecretRow, error) {
	time := db.Now()
	value, err := s.cipher.Encrypt(secret.Value)
	if err != nil {
		return nil, err
	}
	row := AgentSecretRow{
		ID:          db.UUID(),
		Name:        secret.Name,
		Description: secret.Description,
		Value:       value,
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

// Update changes the name, the description, and the value if it has one. It returns nil
// if the secret doesn't exist.
func (s *AgentSecretStore) Update(secretID string, update AgentSecretUpdate) (*AgentSecretRow, error) {
	values := map[string]any{
		"name":        update.Name,
		"description": update.Description,
		"updated_at":  db.Now(),
	}
	if update.Value != nil {
		value, err := s.cipher.Encrypt(*update.Value)
		if err != nil {
			return nil, err
		}
		values["value"] = value
	}
	result := s.DB.Model(&AgentSecretRow{}).Where("id = ?", secretID).Updates(values)
	if result.Error != nil {
		if strings.Contains(result.Error.Error(), "UNIQUE constraint failed") {
			return nil, &DuplicateNameError{}
		}
		return nil, result.Error
	}
	if result.RowsAffected == 0 {
		return nil, nil
	}
	return s.GetSecret(secretID)
}

// Delete returns false if the secret doesn't exist.
func (s *AgentSecretStore) Delete(secretID string) (bool, error) {
	result := s.DB.Delete(&AgentSecretRow{}, "id = ?", secretID)
	return result.RowsAffected > 0, result.Error
}

// ListWithValues has the decrypted values, for what the sandbox gets. It leaves out
// those whose value can't be decrypted.
func (s *AgentSecretStore) ListWithValues() ([]NewAgentSecret, error) {
	var rows []AgentSecretRow
	if err := s.DB.Order("name").Find(&rows).Error; err != nil {
		return nil, err
	}
	secrets := make([]NewAgentSecret, 0, len(rows))
	for _, row := range rows {
		value, err := s.cipher.Decrypt(row.Value)
		if err != nil {
			slog.Warn("Could not decrypt a secret, enter its value again in Settings", "secret", row.Name)
			continue
		}
		secrets = append(secrets, NewAgentSecret{
			Name:        row.Name,
			Description: row.Description,
			Value:       value,
		})
	}
	return secrets, nil
}
