package skills

type SkillFolderRow struct {
	Path    string `gorm:"primaryKey"`
	AddedAt string
}

func (SkillFolderRow) TableName() string { return "skill_folders" }

// SkillRow indexes a SKILL.md file. Its instructions stay in the file.
type SkillRow struct {
	Name        string `gorm:"primaryKey"`
	Description string
	Location    string
	Folder      string
}

func (SkillRow) TableName() string { return "skills" }
