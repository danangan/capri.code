// Package skills indexes the skills in the folders the user picks. A skill is a
// SKILL.md file whose front matter has its name and description.
package skills

type Skill struct {
	Name        string `json:"name"`
	Description string `json:"description"`
	// The SKILL.md file's absolute path.
	Location string `json:"location"`
	// The folder it was found in.
	Folder string `json:"folder"`
	// When a scan last found the file.
	LastSeenAt string `json:"last_seen_at"`
}

type SkillFolder struct {
	Path       string `json:"path"`
	AddedAt    string `json:"added_at"`
	SkillCount int    `json:"skill_count"`
	// The files the last scan of this folder left out, and why.
	Problems []string `json:"problems"`
}

// ScanResult is a folder after indexing it, with the files that couldn't be used.
type ScanResult struct {
	Folder   SkillFolder `json:"folder"`
	Problems []string    `json:"problems"`
}

type SkillNotFoundError struct{}

func (e *SkillNotFoundError) Error() string { return "skill not found" }

type FolderNotFoundError struct{}

func (e *FolderNotFoundError) Error() string { return "skill folder not found" }

type InvalidFolderError struct{ Message string }

func (e *InvalidFolderError) Error() string { return e.Message }
