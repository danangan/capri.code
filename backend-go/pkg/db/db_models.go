package db

// SystemData is data the app generates for itself, such as the encryption salt.
type SystemData struct {
	Key       string `gorm:"primaryKey"`
	Value     string
	CreatedAt string
}

func (SystemData) TableName() string { return "system_data" }
