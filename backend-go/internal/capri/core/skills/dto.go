// Package skills stores skills and finds new ones in files.
package skills

const (
	MaxFiles     = 100
	MaxFileChars = 200000
)

type SkillContent struct {
	Description string `json:"description"`
	Content     string `json:"content"`
}

type SkillUpdate struct {
	SkillContent
	Source string `json:"source"`
}

// SkillDraft is a skill that hasn't been saved.
type SkillDraft struct {
	SkillUpdate
	Name string `json:"name"`
}

type Skill struct {
	SkillDraft
	Enabled   bool   `json:"enabled"`
	UpdatedAt string `json:"updated_at"`
}

type SourceFile struct {
	Path    string `json:"path"`
	Content string `json:"content"`
}

type ExtractionResult struct {
	Skills   []SkillDraft `json:"skills"`
	Problems []string     `json:"problems"`
}

type SkillImportError struct{ Message string }

func (e *SkillImportError) Error() string { return e.Message }
