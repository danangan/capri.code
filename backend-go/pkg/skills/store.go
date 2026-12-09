package skills

import (
	"gorm.io/gorm/clause"

	"github.com/danangrahma/capri-backend-go/pkg/db"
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
	var rows []SkillRow
	if err := s.DB.Order("name").Find(&rows).Error; err != nil {
		return nil, err
	}
	skills := make([]Skill, 0, len(rows))
	for _, row := range rows {
		skills = append(skills, Skill{
			SkillDraft: SkillDraft{
				SkillUpdate: SkillUpdate{
					SkillContent: SkillContent{Description: row.Description, Content: row.Content},
					Source:       row.Source,
				},
				Name: row.Name,
			},
			Enabled:   row.Enabled,
			UpdatedAt: row.UpdatedAt,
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
	row := SkillRow{
		Name: name, Description: skill.Description, Content: skill.Content,
		Source: skill.Source, Enabled: true, UpdatedAt: db.Now(),
	}
	return s.DB.Clauses(clause.OnConflict{
		Columns:   []clause.Column{{Name: "name"}},
		DoUpdates: clause.AssignmentColumns([]string{"description", "content", "source", "updated_at"}),
	}).Create(&row).Error
}

func (s *SkillStore) SetEnabled(name string, enabled bool) (bool, error) {
	result := s.DB.Model(&SkillRow{}).Where("name = ?", name).Update("enabled", enabled)
	return result.RowsAffected > 0, result.Error
}

func (s *SkillStore) Delete(name string) (bool, error) {
	result := s.DB.Delete(&SkillRow{}, "name = ?", name)
	return result.RowsAffected > 0, result.Error
}
