package skills

import (
	"os"
	"path/filepath"
)

// SkillService indexes the skills in the folders the user picked. Only the names,
// descriptions and locations are stored: the agent reads a skill's file when it loads it.
type SkillService struct {
	Store *SkillStore
}

func NewSkillService(store *SkillStore) *SkillService {
	return &SkillService{Store: store}
}

// ListSkills is sorted by name.
func (s *SkillService) ListSkills() ([]Skill, error) {
	return s.Store.ListSkills()
}

func (s *SkillService) ListFolders() ([]SkillFolder, error) {
	return s.Store.ListFolders()
}

// AddFolder indexes it. Adding one that's there already indexes it again.
func (s *SkillService) AddFolder(path string) (ScanResult, error) {
	if !filepath.IsAbs(path) {
		return ScanResult{}, &InvalidFolderError{Message: "Give the folder's full path"}
	}
	path = filepath.Clean(path)
	info, err := os.Stat(path)
	if err != nil {
		return ScanResult{}, &InvalidFolderError{Message: "The folder can't be opened: " + err.Error()}
	}
	if !info.IsDir() {
		return ScanResult{}, &InvalidFolderError{Message: "That's a file, not a folder"}
	}
	if err := s.Store.AddFolder(path); err != nil {
		return ScanResult{}, err
	}
	return s.index(path)
}

func (s *SkillService) RemoveFolder(path string) error {
	removed, err := s.Store.RemoveFolder(path)
	if err != nil {
		return err
	}
	if !removed {
		return &FolderNotFoundError{}
	}
	return nil
}

// Rescan indexes every folder again, in the order they were added, so the first one
// keeps a name two folders use.
func (s *SkillService) Rescan() ([]ScanResult, error) {
	folders, err := s.Store.ListFolders()
	if err != nil {
		return nil, err
	}
	results := make([]ScanResult, 0, len(folders))
	for _, folder := range folders {
		// Clear every folder first, so a name only moves to a later folder if the
		// earlier one dropped it
		if _, err := s.Store.ReplaceFolderSkills(folder.Path, nil); err != nil {
			return nil, err
		}
	}
	for _, folder := range folders {
		result, err := s.index(folder.Path)
		if err != nil {
			return nil, err
		}
		results = append(results, result)
	}
	return results, nil
}

func (s *SkillService) index(path string) (ScanResult, error) {
	var found []Skill
	var problems []string
	if info, err := os.Stat(path); err != nil || !info.IsDir() {
		problems = []string{path + ": the folder is gone or can't be opened"}
	} else {
		found, problems = scanFolder(path)
	}
	taken, err := s.Store.ReplaceFolderSkills(path, found)
	if err != nil {
		return ScanResult{}, err
	}
	folder, err := s.Store.GetFolder(path)
	if err != nil {
		return ScanResult{}, err
	}
	if folder == nil {
		return ScanResult{}, &FolderNotFoundError{}
	}
	problems = append(problems, taken...)
	if problems == nil {
		problems = []string{}
	}
	return ScanResult{Folder: *folder, Problems: problems}, nil
}
