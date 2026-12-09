package skills

// Reads text files from public GitHub repositories. They're only kept in memory.

import (
	"archive/tar"
	"compress/gzip"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"path"
	"regexp"
	"strings"
	"time"
)

const (
	ArchiveURL       = "https://codeload.github.com/%s/%s/tar.gz/%s"
	GitHubTimeout    = 60
	MaxDownloadBytes = 50_000_000
	MaxUnpackedBytes = 500_000_000
	MaxEntries       = 50_000
)

var textSuffixes = map[string]bool{
	".md": true, ".mdc": true, ".markdown": true, ".txt": true,
}

var validPart = regexp.MustCompile(`^[\w.-]+$`)

type GitHubSource struct {
	Owner  string
	Repo   string
	Ref    string
	Path   string
	IsFile bool
}

func (s GitHubSource) URL(filePath string) string {
	repo := "https://github.com/" + s.Owner + "/" + s.Repo
	return repo + "/blob/" + url.PathEscape(s.Ref) + "/" + url.PathEscape(filePath)
}

// ParseURL parses a public GitHub repository, folder or file URL. Branches with a
// slash in their name aren't supported, since the URL doesn't show where the name ends.
func ParseURL(rawURL string) (GitHubSource, error) {
	errorMessage := &SkillImportError{Message: "Enter the URL of a public GitHub repository, or of a folder or file in it, such as https://github.com/owner/repo/tree/main/skills"}
	parsed, err := url.Parse(strings.TrimSpace(rawURL))
	if err != nil {
		return GitHubSource{}, errorMessage
	}
	if parsed.Scheme != "https" || (parsed.Hostname() != "github.com" && parsed.Hostname() != "www.github.com") || parsed.Port() != "" || parsed.User != nil {
		return GitHubSource{}, errorMessage
	}
	var parts []string
	for _, part := range strings.Split(parsed.Path, "/") {
		if part == "" {
			continue
		}
		decoded, err := url.PathUnescape(part)
		if err != nil {
			return GitHubSource{}, errorMessage
		}
		if decoded == "." || decoded == ".." || strings.ContainsAny(decoded, `/\`) {
			return GitHubSource{}, errorMessage
		}
		parts = append(parts, decoded)
	}
	kind, ref := "tree", "HEAD"
	var filePath []string
	switch {
	case len(parts) == 2:
	case len(parts) >= 4 && (parts[2] == "tree" || parts[2] == "blob"):
		kind, ref, filePath = parts[2], parts[3], parts[4:]
	default:
		return GitHubSource{}, errorMessage
	}
	owner, repo := parts[0], strings.TrimSuffix(parts[1], ".git")
	if !validPart.MatchString(owner) || !validPart.MatchString(repo) || !validPart.MatchString(ref) ||
		repo == "" || repo == "." || repo == ".." || (kind == "blob" && len(filePath) == 0) {
		return GitHubSource{}, errorMessage
	}
	return GitHubSource{
		Owner: owner, Repo: repo, Ref: ref,
		Path: strings.Join(filePath, "/"), IsFile: kind == "blob",
	}, nil
}

func isWanted(filePath string, source GitHubSource) bool {
	if source.IsFile {
		return filePath == source.Path
	}
	if source.Path == "" {
		return textSuffixes[strings.ToLower(path.Ext(filePath))]
	}
	if filePath != source.Path && !strings.HasPrefix(filePath, strings.TrimRight(source.Path, "/")+"/") {
		return false
	}
	return textSuffixes[strings.ToLower(path.Ext(filePath))]
}

func isSkill(filePath string) bool {
	return strings.ToLower(path.Base(filePath)) == "skill.md"
}

func readArchive(reader io.Reader, source GitHubSource) (map[string]string, map[string]string, error) {
	files := map[string]string{}
	problems := map[string]string{}
	gzipReader, err := gzip.NewReader(reader)
	if err != nil {
		return nil, nil, err
	}
	defer gzipReader.Close()
	archive := tar.NewReader(gzipReader)
	unpacked := int64(0)
	for entries := 1; ; entries++ {
		header, err := archive.Next()
		if err == io.EOF {
			break
		}
		if err != nil {
			return nil, nil, err
		}
		unpacked += header.Size
		if unpacked > MaxUnpackedBytes || entries > MaxEntries {
			return nil, nil, &SkillImportError{Message: "The repository is too large"}
		}
		// Without the folder that GitHub puts everything in
		parts := strings.Split(header.Name, "/")
		if len(parts) < 2 {
			continue
		}
		filePath := strings.Join(parts[1:], "/")
		if header.Typeflag != tar.TypeReg || !isWanted(filePath, source) {
			continue
		}
		if header.Size > MaxFileChars {
			problems[filePath] = "it's too large"
			continue
		}
		data, err := io.ReadAll(io.LimitReader(archive, MaxFileChars+1))
		if err != nil {
			problems[filePath] = "it couldn't be read"
			continue
		}
		if !isText(data) {
			problems[filePath] = "it isn't text"
			continue
		}
		files[filePath] = string(data)
	}
	return files, problems, nil
}

func isText(data []byte) bool {
	for _, b := range data {
		if b == 0 {
			return false
		}
	}
	return true
}

// FetchFiles returns the SKILL.md files, or all text files if there aren't any, and why
// any others couldn't be read. Their paths are URLs.
func FetchFiles(rawURL string) ([]SourceFile, []string, error) {
	source, err := ParseURL(rawURL)
	if err != nil {
		return nil, nil, err
	}
	archiveURL := fmt.Sprintf(ArchiveURL, source.Owner, source.Repo, source.Ref)
	client := &http.Client{Timeout: GitHubTimeout * time.Second}
	request, err := http.NewRequest(http.MethodGet, archiveURL, nil)
	if err != nil {
		return nil, nil, &SkillImportError{Message: "Could not reach GitHub"}
	}
	response, err := client.Do(request)
	if err != nil {
		return nil, nil, &SkillImportError{Message: "Could not reach GitHub"}
	}
	defer response.Body.Close()
	if response.StatusCode == http.StatusNotFound {
		return nil, nil, &SkillImportError{Message: "GitHub couldn't find it. Check the URL, and that the repository is public. Branches with a slash in their name aren't supported."}
	}
	if response.StatusCode != http.StatusOK {
		return nil, nil, &SkillImportError{Message: fmt.Sprintf("GitHub returned an error (%d)", response.StatusCode)}
	}
	files, problems, err := readArchive(io.LimitReader(response.Body, MaxDownloadBytes+1), source)
	if err != nil {
		if importError, ok := err.(*SkillImportError); ok {
			return nil, nil, importError
		}
		return nil, nil, &SkillImportError{Message: "Could not read the files from GitHub"}
	}
	anySkill := false
	for filePath := range files {
		if isSkill(filePath) {
			anySkill = true
		}
	}
	for filePath := range problems {
		if isSkill(filePath) {
			anySkill = true
		}
	}
	if anySkill {
		for filePath := range files {
			if !isSkill(filePath) {
				delete(files, filePath)
			}
		}
		for filePath := range problems {
			if !isSkill(filePath) {
				delete(problems, filePath)
			}
		}
	}
	if len(files) == 0 && len(problems) == 0 {
		return nil, nil, &SkillImportError{Message: "There are no Markdown or text files there"}
	}
	if len(files) > MaxFiles {
		return nil, nil, &SkillImportError{Message: fmt.Sprintf("There are %d files, but the limit is %d. Use the URL of a folder with fewer.", len(files), MaxFiles)}
	}
	sourceFiles := make([]SourceFile, 0, len(files))
	for filePath, text := range files {
		sourceFiles = append(sourceFiles, SourceFile{Path: source.URL(filePath), Content: text})
	}
	problemList := make([]string, 0, len(problems))
	for filePath, why := range problems {
		problemList = append(problemList, filePath+": "+why)
	}
	return sourceFiles, problemList, nil
}
