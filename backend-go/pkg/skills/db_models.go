package skills

type SkillRow struct {
	Name        string `gorm:"primaryKey"`
	Description string
	Content     string
	Source      string
	Enabled     bool
	UpdatedAt   string
}

func (SkillRow) TableName() string { return "skills" }
