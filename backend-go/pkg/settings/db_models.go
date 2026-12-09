package settings

// The only row.
type UserConfigRow struct {
	ID        int            `json:"id"`
	Config    map[string]any `json:"config"`
	UpdatedAt string         `json:"updated_at"`
}
