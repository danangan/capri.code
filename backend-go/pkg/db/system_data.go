package db

import (
	"context"
	"encoding/hex"

	"gorm.io/gorm/clause"

	"github.com/danangrahma/capri-backend-go/pkg/security"
)

const SaltBytes = 32

// SystemDataStore stores data the app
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
	tx := s.DB.WithContext(context.Background())
	// The API and worker can both get here, so the first one to insert wins.
	salt := SystemData{Key: "salt", Value: security.RandomHex(SaltBytes), CreatedAt: Now()}
	if err := tx.Clauses(clause.OnConflict{DoNothing: true}).Create(&salt).Error; err != nil {
		return nil, err
	}
	var saved SystemData
	if err := tx.Take(&saved, "key = ?", "salt").Error; err != nil {
		return nil, err
	}
	return hex.DecodeString(saved.Value)
}
