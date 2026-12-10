package skills

import "gorm.io/gorm"

type SkillFolderRow struct {
	Path    string `gorm:"primaryKey"`
	AddedAt string
	// The files the last scan of this folder left out, and why
	Problems []string `gorm:"serializer:json"`
}

func (SkillFolderRow) TableName() string { return "skill_folders" }

func (f *SkillFolderRow) AfterFind(*gorm.DB) error {
	if f.Problems == nil {
		f.Problems = []string{}
	}
	return nil
}

// SkillRow indexes a SKILL.md file. Its instructions stay in the file.
type SkillRow struct {
	Name        string `gorm:"primaryKey"`
	Description string
	Location    string
	Folder      string
	// When a scan last found the file
	LastSeenAt string
}

func (SkillRow) TableName() string { return "skills" }
