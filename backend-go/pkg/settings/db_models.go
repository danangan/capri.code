package settings

import "encoding/json"

// UserConfigRow is the only row: each section of the settings, as JSON.
type UserConfigRow struct {
	ID        int                        `gorm:"primaryKey"`
	Config    map[string]json.RawMessage `gorm:"serializer:json"`
	UpdatedAt string
}

func (UserConfigRow) TableName() string { return "user_config" }
