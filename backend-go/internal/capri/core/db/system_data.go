package db

import (
	"context"
	"encoding/hex"

	"github.com/danangrahma/capri-backend-go/internal/capri/core/security"
)

const SaltBytes = 32

// SystemDataStore mirrors db.system_data.SystemDataStore. It stores data the app
// generates for itself.
type SystemDataStore struct {
	*BaseStore
}

func NewSystemDataStore(path string) (*SystemDataStore, error) {
	store, err := NewBaseStore(path)
	if err != nil {
		return nil, err
	}
	return &SystemDataStore{BaseStore: store}, nil
}

func (s *SystemDataStore) GetOrCreateSalt() ([]byte, error) {
	ctx := context.Background()
	// The API and worker can both get here, so the first one to insert wins.
	if _, err := s.Engine.DB.ExecContext(ctx,
		`INSERT INTO system_data (key, value, created_at) VALUES ('salt', ?, ?)
		 ON CONFLICT (key) DO NOTHING`,
		security.RandomHex(SaltBytes), Now(),
	); err != nil {
		return nil, err
	}
	var value string
	if err := s.Engine.DB.QueryRowContext(ctx,
		`SELECT value FROM system_data WHERE key = 'salt'`,
	).Scan(&value); err != nil {
		return nil, err
	}
	return hex.DecodeString(value)
}
