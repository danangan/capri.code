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
		list = append(list, Skill(row))
	}
	return list, nil
}

// ListFolders is in the order they were added, with each folder's skill count and the
// files its last scan left out.
func (s *SkillStore) ListFolders() ([]SkillFolder, error) {
	var rows []SkillFolderRow
	if err := s.DB.Order("added_at, path").Find(&rows).Error; err != nil {
		return nil, err
	}
	var counts []struct {
		Folder string
		Count  int
	}
	if err := s.DB.Model(&SkillRow{}).Select("folder, count(*) AS count").Group("folder").Scan(&counts).Error; err != nil {
		return nil, err
	}
	byFolder := make(map[string]int, len(counts))
	for _, count := range counts {
		byFolder[count.Folder] = count.Count
	}
	folders := make([]SkillFolder, 0, len(rows))
	for _, row := range rows {
		folders = append(folders, SkillFolder{
			Path:       row.Path,
			AddedAt:    row.AddedAt,
			SkillCount: byFolder[row.Path],
			Problems:   row.Problems,
		})
	}
	return folders, nil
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
		Create(&SkillFolderRow{Path: path, AddedAt: db.Now(), Problems: []string{}}).Error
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

// ClearFolderSkills drops a folder's skills, so a rescan can index every folder from
// scratch before adding any back. It keeps the files the last scan left out.
func (s *SkillStore) ClearFolderSkills(folder string) error {
	return s.DB.Delete(&SkillRow{}, "folder = ?", folder).Error
}

// IndexFolder makes found the folder's skills, each seen now, and records what the scan
// left out. A name another folder already has stays with that folder, and is left out
// too. It returns everything left out, the scan's problems and the shared names.
func (s *SkillStore) IndexFolder(folder string, found []Skill, problems []string) ([]string, error) {
	seen := db.Now()
	leftOut := make([]string, 0, len(problems)+len(found))
	leftOut = append(leftOut, problems...)
	err := s.Transaction(context.Background(), func(tx *gorm.DB) error {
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
				leftOut = append(leftOut, fmt.Sprintf("%s: %s is already the name of %s", skill.Location, skill.Name, other.Location))
				continue
			}
			row := SkillRow{
				Name:        skill.Name,
				Description: skill.Description,
				Location:    skill.Location,
				Folder:      folder,
				LastSeenAt:  seen,
			}
			if err := tx.Create(&row).Error; err != nil {
				return err
			}
		}
		return tx.Model(&SkillFolderRow{}).Where("path = ?", folder).
			Update("problems", db.MarshalJSON(leftOut)).Error
	})
	return leftOut, err
}
