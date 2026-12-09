package skills

type SkillRow struct {
	Name        string `json:"name"`
	Description string `json:"description"`
	Content     string `json:"content"`
	Source      string `json:"source"`
	Enabled     bool   `json:"enabled"`
	UpdatedAt   string `json:"updated_at"`
}
