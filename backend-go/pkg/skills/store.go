package skills

import (
	"context"
	"fmt"

	"gorm.io/gorm"
	"gorm.io/gorm/clause"

	"github.com/danangan/capri/backend-go/pkg/db"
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
	list := make([]Skill, 0, len(rows))
	for _, row := range rows {
		list = append(list, Skill{Name: row.Name, Description: row.Description, Location: row.Location, Folder: row.Folder})
	}
	return list, nil
}

// ListFolders is in the order they were added.
func (s *SkillStore) ListFolders() ([]SkillFolder, error) {
	folders := []SkillFolder{}
	err := s.DB.Raw(`SELECT f.path, f.added_at,
		(SELECT COUNT(*) FROM skills WHERE skills.folder = f.path) AS skill_count
		FROM skill_folders f ORDER BY f.added_at, f.path`).Scan(&folders).Error
	return folders, err
}

func (s *SkillStore) GetFolder(path string) (*SkillFolder, error) {
	folders, err := s.ListFolders()
	if err != nil {
		return nil, err
	}
	for _, folder := range folders {
		if folder.Path == path {
			return &folder, nil
		}
	}
	return nil, nil
}

// AddFolder does nothing if it's already there.
func (s *SkillStore) AddFolder(path string) error {
	return s.DB.Clauses(clause.OnConflict{DoNothing: true}).
		Create(&SkillFolderRow{Path: path, AddedAt: db.Now()}).Error
}

// RemoveFolder removes its skills too.
func (s *SkillStore) RemoveFolder(path string) (bool, error) {
	removed := false
	err := s.Transaction(context.Background(), func(tx *gorm.DB) error {
		if err := tx.Delete(&SkillRow{}, "folder = ?", path).Error; err != nil {
			return err
		}
		result := tx.Delete(&SkillFolderRow{}, "path = ?", path)
		removed = result.RowsAffected > 0
		return result.Error
	})
	return removed, err
}

// ReplaceFolderSkills makes found the folder's skills. A name another folder already
// has stays with that folder, and is returned as a problem.
func (s *SkillStore) ReplaceFolderSkills(folder string, found []Skill) ([]string, error) {
	var problems []string
	err := s.Transaction(context.Background(), func(tx *gorm.DB) error {
		problems = nil
		if err := tx.Delete(&SkillRow{}, "folder = ?", folder).Error; err != nil {
			return err
		}
		for _, skill := range found {
			var other SkillRow
			taken, err := db.Found(&other, tx.Take(&other, "name = ?", skill.Name).Error)
			if err != nil {
				return err
			}
			if taken != nil {
				problems = append(problems, fmt.Sprintf("%s: %s is already the name of %s", skill.Location, skill.Name, other.Location))
				continue
			}
			row := SkillRow{Name: skill.Name, Description: skill.Description, Location: skill.Location, Folder: folder}
			if err := tx.Create(&row).Error; err != nil {
				return err
			}
		}
		return nil
	})
	return problems, err
}
