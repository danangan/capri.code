package skills

import (
	"bytes"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"unicode/utf8"
)

const (
	// The most files load_skills lists, so a big folder can't fill the context window
	maxListedFiles = 100
	// The largest file load_skills reads, other than SKILL.md
	maxSkillFileBytes = 1 << 20
)

// skillFile is a file in a skill's folder, other than its SKILL.md.
type skillFile struct {
	Path string // Relative to the skill's folder, with slashes
	Size int64
}

// listSkillFiles lists the files next to a SKILL.md and in its subfolders, skipping
// hidden and dependency folders, and subfolders that are skills of their own.
func listSkillFiles(location string) ([]skillFile, bool, error) {
	root := filepath.Dir(location)
	var files []skillFile
	more := false
	err := filepath.WalkDir(root, func(path string, entry fs.DirEntry, err error) error {
		if err != nil {
			if entry != nil && entry.IsDir() && path != root {
				return fs.SkipDir
			}
			return nil
		}
		name := entry.Name()
		if entry.IsDir() {
			if path == root {
				return nil
			}
			if strings.HasPrefix(name, ".") || skippedDirs[name] {
				return fs.SkipDir
			}
			if _, err := os.Stat(filepath.Join(path, SkillFileName)); err == nil {
				return fs.SkipDir
			}
			return nil
		}
		if path == location || strings.HasPrefix(name, ".") || !entry.Type().IsRegular() {
			return nil
		}
		if len(files) == maxListedFiles {
			more = true
			return fs.SkipAll
		}
		info, err := entry.Info()
		if err != nil {
			return nil
		}
		relative, _ := filepath.Rel(root, path)
		files = append(files, skillFile{Path: filepath.ToSlash(relative), Size: info.Size()})
		return nil
	})
	return files, more, err
}

// readSkillFile reads a text file in the skill's folder. The path can't leave the
// folder, even through a symbolic link, or go into a hidden folder.
func readSkillFile(location, relative string) (string, error) {
	cleaned := filepath.Clean(filepath.FromSlash(relative))
	if relative == "" || filepath.IsAbs(cleaned) || cleaned == "." || cleaned == ".." ||
		strings.HasPrefix(cleaned, ".."+string(filepath.Separator)) {
		return "", errors.New("give a path inside the skill's folder, as load_skills lists it")
	}
	for _, segment := range strings.Split(cleaned, string(filepath.Separator)) {
		if strings.HasPrefix(segment, ".") {
			return "", errors.New("hidden files and folders can't be read")
		}
	}
	root, err := filepath.EvalSymlinks(filepath.Dir(location))
	if err != nil {
		return "", err
	}
	target, err := filepath.EvalSymlinks(filepath.Join(root, cleaned))
	if err != nil {
		if errors.Is(err, fs.ErrNotExist) {
			return "", fmt.Errorf("%s doesn't exist", relative)
		}
		return "", err
	}
	if inside, err := filepath.Rel(root, target); err != nil || inside == ".." || strings.HasPrefix(inside, ".."+string(filepath.Separator)) {
		return "", errors.New("the path leads outside the skill's folder")
	}
	info, err := os.Stat(target)
	if err != nil {
		return "", err
	}
	if !info.Mode().IsRegular() {
		return "", fmt.Errorf("%s isn't a file", relative)
	}
	if info.Size() > maxSkillFileBytes {
		return "", fmt.Errorf("%s is larger than %d bytes", relative, maxSkillFileBytes)
	}
	content, err := os.ReadFile(target)
	if err != nil {
		return "", err
	}
	if !utf8.Valid(content) || bytes.IndexByte(content, 0) >= 0 {
		return "", fmt.Errorf("%s isn't a text file", relative)
	}
	return string(content), nil
}

func formatSize(size int64) string {
	switch {
	case size < 1024:
		return fmt.Sprintf("%d B", size)
	case size < 1024*1024:
		return fmt.Sprintf("%.1f KB", float64(size)/1024)
	default:
		return fmt.Sprintf("%.1f MB", float64(size)/(1024*1024))
	}
}

// describeSkillFiles is the list load_skills adds after a skill's instructions, or "".
func describeSkillFiles(location string) string {
	files, more, err := listSkillFiles(location)
	if err != nil || len(files) == 0 {
		return ""
	}
	lines := []string{"Other files in this skill. Read one with load_skills and its path as file:"}
	for _, file := range files {
		lines = append(lines, fmt.Sprintf("- %s (%s)", file.Path, formatSize(file.Size)))
	}
	if more {
		lines = append(lines, fmt.Sprintf("There are more than %d. Only these can be listed, but the others can still be read by path.", maxListedFiles))
	}
	return strings.Join(lines, "\n")
}
