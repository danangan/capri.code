package skills

import "strings"

type SkillNotFoundError struct{}

func (e *SkillNotFoundError) Error() string { return "skill not found" }

// SkillService mirrors skills.service.SkillService: saved skills, and finding new ones
// in files.
type SkillService struct {
	Store     *SkillStore
	Extractor *SkillExtractor
}

func NewSkillService(store *SkillStore, extractor *SkillExtractor) *SkillService {
	return &SkillService{Store: store, Extractor: extractor}
}

// ListSkills is sorted by name.
func (s *SkillService) ListSkills() ([]Skill, error) {
	return s.Store.ListSkills()
}

// ExtractFromFiles doesn't save them, so that the user can review them first.
func (s *SkillService) ExtractFromFiles(files []SourceFile) (ExtractionResult, error) {
	if s.Extractor == nil {
		return ExtractionResult{Skills: []SkillDraft{}, Problems: []string{}}, &SkillImportError{Message: "The LLM server isn't configured"}
	}
	return s.Extractor.Extract(files)
}

// ExtractFromGithub doesn't save them, so that the user can review them first.
func (s *SkillService) ExtractFromGithub(url string) (ExtractionResult, error) {
	files, problems, err := FetchFiles(url)
	if err != nil {
		return ExtractionResult{}, err
	}
	if len(files) == 0 {
		message := "There are no files there"
		if len(problems) > 0 {
			message = joinLimited(problems, 3, "; ")
		}
		return ExtractionResult{}, &SkillImportError{Message: message}
	}
	if s.Extractor == nil {
		return ExtractionResult{}, &SkillImportError{Message: "The LLM server isn't configured"}
	}
	result, err := s.Extractor.Extract(files)
	if err != nil {
		return ExtractionResult{}, err
	}
	result.Problems = append(problems, result.Problems...)
	return result, nil
}

// Save replaces the one with the same name, but not whether it's enabled.
func (s *SkillService) Save(name string, skill SkillUpdate) error {
	return s.Store.Save(name, skill)
}

func (s *SkillService) SetEnabled(name string, enabled bool) error {
	changed, err := s.Store.SetEnabled(name, enabled)
	if err != nil {
		return err
	}
	if !changed {
		return &SkillNotFoundError{}
	}
	return nil
}

func (s *SkillService) Delete(name string) error {
	deleted, err := s.Store.Delete(name)
	if err != nil {
		return err
	}
	if !deleted {
		return &SkillNotFoundError{}
	}
	return nil
}

func joinLimited(items []string, max int, separator string) string {
	if len(items) > max {
		items = items[:max]
	}
	return strings.Join(items, separator)
}
