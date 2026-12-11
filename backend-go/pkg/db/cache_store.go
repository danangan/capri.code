package db

import (
	"time"

	"gorm.io/gorm/clause"
)

// CacheRow is one entry in the key-value cache table. It's system-wide: any store can
// use it for results that are worth keeping for a while.
type CacheRow struct {
	Key       string `gorm:"primaryKey"`
	Value     string
	ExpiresAt string
}

func (CacheRow) TableName() string { return "cache" }

// CacheStore reads and writes the cache table. Entries past their expiry are treated as
// missing, so the caller recomputes them.
type CacheStore struct {
	*BaseStore
	// Now is the clock used to decide whether an entry has expired; tests replace it.
	Now func() time.Time
}

func NewCacheStore(path string) (*CacheStore, error) {
	store, err := NewBaseStore(path)
	if err != nil {
		return nil, err
	}
	return &CacheStore{BaseStore: store, Now: time.Now}, nil
}

// Get returns the entry if it exists and hasn't expired. An expired entry is deleted
// opportunistically, so the table doesn't fill up with dead keys.
func (s *CacheStore) Get(key string) (*string, error) {
	var row CacheRow
	found, err := Found(&row, s.DB.Take(&row, "key = ?", key).Error)
	if err != nil || found == nil {
		return nil, err
	}
	if row.ExpiresAt <= ToText(s.Now()) {
		_ = s.DB.Delete(&CacheRow{}, "key = ?", key)
		return nil, nil
	}
	value := row.Value
	return &value, nil
}

// Set stores value under key until expiresAt. It overwrites an existing key.
func (s *CacheStore) Set(key, value, expiresAt string) error {
	row := CacheRow{Key: key, Value: value, ExpiresAt: expiresAt}
	return s.DB.Clauses(clause.OnConflict{
		Columns:   []clause.Column{{Name: "key"}},
		DoUpdates: clause.AssignmentColumns([]string{"value", "expires_at"}),
	}).Create(&row).Error
}

// Delete drops an entry, so the next Get misses and the caller recomputes it. Deleting a
// missing key is not an error.
func (s *CacheStore) Delete(key string) error {
	return s.DB.Delete(&CacheRow{}, "key = ?", key).Error
}

// CleanExpired deletes every entry whose expiry has passed.
func (s *CacheStore) CleanExpired() error {
	return s.DB.Delete(&CacheRow{}, "expires_at <= ?", ToText(s.Now())).Error
}
