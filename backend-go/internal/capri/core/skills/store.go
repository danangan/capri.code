package skills

import (
	"context"

	"github.com/danangrahma/capri-backend-go/internal/capri/core/db"
)

type SkillStore struct {
	*db.BaseStore
}

func NewSkillStore(path string) (*SkillStore, error) {
	store, err := db.NewBaseStore(path)
	if err != nil {
		return nil, err
	}
	return &SkillStore{BaseStore: store}, nil
}

// ListSkills is sorted by name.
func (s *SkillStore) ListSkills() ([]Skill, error) {
	rows, err := s.QueryRows(context.Background(), `
		SELECT name, description, content, source, enabled, updated_at
		FROM skills ORDER BY name`)
	if err != nil {
		return nil, err
	}
	skills := make([]Skill, 0, len(rows))
	for _, row := range rows {
		skills = append(skills, Skill{
			SkillDraft: SkillDraft{
				SkillUpdate: SkillUpdate{
					SkillContent: SkillContent{
						Description: db.String(row, "description"),
						Content:     db.String(row, "content"),
					},
					Source: db.String(row, "source"),
				},
				Name: db.String(row, "name"),
			},
			Enabled:   db.Bool(row, "enabled"),
			UpdatedAt: db.String(row, "updated_at"),
		})
	}
	return skills, nil
}

func (s *SkillStore) ListEnabled() ([]Skill, error) {
	all, err := s.ListSkills()
	if err != nil {
		return nil, err
	}
	enabled := make([]Skill, 0, len(all))
	for _, skill := range all {
		if skill.Enabled {
			enabled = append(enabled, skill)
		}
	}
	return enabled, nil
}

// Save replaces the one with the same name, if there is one, but doesn't change whether
// it's enabled.
func (s *SkillStore) Save(name string, skill SkillUpdate) error {
	_, err := s.Engine.DB.ExecContext(context.Background(), `
		INSERT INTO skills (name, description, content, source, updated_at)
		VALUES (?, ?, ?, ?, ?)
		ON CONFLICT (name) DO UPDATE SET
			description = excluded.description,
			content = excluded.content,
			source = excluded.source,
			updated_at = excluded.updated_at`,
		name, skill.Description, skill.Content, skill.Source, db.Now(),
	)
	return err
}

func (s *SkillStore) SetEnabled(name string, enabled bool) (bool, error) {
	value := 0
	if enabled {
		value = 1
	}
	result, err := s.Engine.DB.ExecContext(context.Background(),
		`UPDATE skills SET enabled = ? WHERE name = ?`, value, name)
	if err != nil {
		return false, err
	}
	return db.RowsChanged(result) > 0, nil
}

func (s *SkillStore) Delete(name string) (bool, error) {
	result, err := s.Engine.DB.ExecContext(context.Background(),
		`DELETE FROM skills WHERE name = ?`, name)
	if err != nil {
		return false, err
	}
	return db.RowsChanged(result) > 0, nil
}
