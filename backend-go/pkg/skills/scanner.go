package skills

import (
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"regexp"
	"strings"
)

const (
	SkillFileName = "SKILL.md"
	// A folder such as the home folder would take long to walk, so the walk stops here
	maxScanEntries = 20000
	maxScanDepth   = 6
	// Only the front matter is read when indexing
	maxFrontMatterBytes = 64 * 1024
	maxDescriptionRunes = 1024
)

// Folders that hold dependencies or build output, not skills
var skippedDirs = map[string]bool{"node_modules": true, "vendor": true, "target": true, "dist": true, "build": true}

var nonName = regexp.MustCompile(`[^a-z0-9]+`)

func toName(text string) string {
	name := strings.Trim(nonName.ReplaceAllString(strings.ToLower(text), "-"), "-")
	if len(name) > 64 {
		name = strings.Trim(name[:64], "-")
	}
	return name
}

// scanFolder finds the SKILL.md files under folder. Two with the same name keep the
// first found.
func scanFolder(folder string) ([]Skill, []string) {
	var found []Skill
	var problems []string
	seen := map[string]string{}
	entries := 0
	err := filepath.WalkDir(folder, func(path string, entry fs.DirEntry, err error) error {
		if err != nil {
			problems = append(problems, fmt.Sprintf("%s: %v", path, err))
			if entry != nil && entry.IsDir() {
				return fs.SkipDir
			}
			return nil
		}
		entries++
		if entries > maxScanEntries {
			problems = append(problems, fmt.Sprintf("Stopped after %d files: pick a folder with fewer files", maxScanEntries))
			return fs.SkipAll
		}
		if entry.IsDir() {
			if path == folder {
				return nil
			}
			name := entry.Name()
			depth := strings.Count(strings.TrimPrefix(path, folder), string(filepath.Separator))
			if strings.HasPrefix(name, ".") || skippedDirs[name] || depth > maxScanDepth {
				return fs.SkipDir
			}
			return nil
		}
		if !strings.EqualFold(entry.Name(), SkillFileName) {
			return nil
		}
		skill, problem := readSkill(path)
		if problem != "" {
			problems = append(problems, fmt.Sprintf("%s: %s", path, problem))
			return nil
		}
		skill.Folder = folder
		if other, taken := seen[skill.Name]; taken {
			problems = append(problems, fmt.Sprintf("%s: %s is already the name of %s", path, skill.Name, other))
			return nil
		}
		seen[skill.Name] = path
		found = append(found, skill)
		return nil
	})
	if err != nil {
		problems = append(problems, err.Error())
	}
	return found, problems
}

// readSkill reads a SKILL.md's name and description. Without a name, it's named after
// its folder.
func readSkill(path string) (Skill, string) {
	file, err := os.Open(path)
	if err != nil {
		return Skill{}, err.Error()
	}
	defer file.Close()
	head, err := io.ReadAll(io.LimitReader(file, maxFrontMatterBytes))
	if err != nil {
		return Skill{}, err.Error()
	}
	fields, _, ok := parseFrontMatter(string(head))
	if !ok {
		return Skill{}, "it has no front matter with a name and description"
	}
	name := toName(fields["name"])
	if name == "" {
		name = toName(filepath.Base(filepath.Dir(path)))
	}
	if name == "" {
		return Skill{}, "it has no name"
	}
	description := strings.Join(strings.Fields(fields["description"]), " ")
	if description == "" {
		return Skill{}, "its front matter has no description"
	}
	if runes := []rune(description); len(runes) > maxDescriptionRunes {
		description = string(runes[:maxDescriptionRunes]) + "…"
	}
	return Skill{Name: name, Description: description, Location: path}, ""
}

// readInstructions is a skill's file without its front matter.
func readInstructions(location string, maxBytes int64) (string, error) {
	info, err := os.Stat(location)
	if err != nil {
		if errors.Is(err, fs.ErrNotExist) {
			return "", fmt.Errorf("%s no longer exists", location)
		}
		return "", err
	}
	if info.Size() > maxBytes {
		return "", fmt.Errorf("%s is larger than %d bytes", location, maxBytes)
	}
	content, err := os.ReadFile(location)
	if err != nil {
		return "", err
	}
	_, body, ok := parseFrontMatter(string(content))
	if !ok {
		body = string(content)
	}
	return strings.TrimSpace(body), nil
}
