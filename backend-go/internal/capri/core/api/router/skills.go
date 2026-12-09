package router

import (
	"net/http"
	"regexp"
	"strings"
	"unicode/utf8"

	"github.com/danangrahma/capri-backend-go/internal/capri/core/skills"
)

var skillNamePattern = regexp.MustCompile(`^[a-z0-9]+(-[a-z0-9]+)*$`)

type skillUpdateBody struct {
	Description string `json:"description"`
	Content     string `json:"content"`
	Source      string `json:"source"`
}

type skillStatusBody struct {
	Enabled bool `json:"enabled"`
}

type sourceFileBody struct {
	Path    string `json:"path"`
	Content string `json:"content"`
}

type extractFilesBody struct {
	Files []sourceFileBody `json:"files"`
}

type extractGithubBody struct {
	URL string `json:"url"`
}

func oneLine(text string) string {
	return strings.Join(strings.Fields(text), " ")
}

// CreateSkillRouter mirrors api/router/skills.py.
func CreateSkillRouter(service *skills.SkillService) *Router {
	r := New()
	r.Handle(http.MethodGet, "/skills", func(w http.ResponseWriter, request *http.Request, params Params) {
		list, err := service.ListSkills()
		if err != nil {
			WriteError(w, http.StatusInternalServerError, err.Error())
			return
		}
		WriteJSON(w, http.StatusOK, list)
	})

	r.Handle(http.MethodPost, "/skills/extract", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body extractFilesBody
		if !DecodeJSON(w, request, &body) {
			return
		}
		if len(body.Files) < 1 || len(body.Files) > skills.MaxFiles {
			WriteValidation(w, "files must have between 1 and 100 items")
			return
		}
		files := make([]skills.SourceFile, 0, len(body.Files))
		for _, file := range body.Files {
			if file.Path == "" || len(file.Path) > 1000 {
				WriteValidation(w, "each file's path must be between 1 and 1000 characters")
				return
			}
			if len(file.Content) > skills.MaxFileChars {
				WriteValidation(w, "each file's content must be at most 200000 characters")
				return
			}
			files = append(files, skills.SourceFile{Path: file.Path, Content: file.Content})
		}
		result, err := service.ExtractFromFiles(files)
		if err != nil {
			writeSkillError(w, err)
			return
		}
		WriteJSON(w, http.StatusOK, result)
	})

	r.Handle(http.MethodPost, "/skills/extract-github", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body extractGithubBody
		if !DecodeJSON(w, request, &body) {
			return
		}
		if len(body.URL) > 1000 {
			WriteValidation(w, "url must be at most 1000 characters")
			return
		}
		result, err := service.ExtractFromGithub(body.URL)
		if err != nil {
			writeSkillError(w, err)
			return
		}
		WriteJSON(w, http.StatusOK, result)
	})

	r.Handle(http.MethodPut, "/skills/{name}", func(w http.ResponseWriter, request *http.Request, params Params) {
		name := params["name"]
		if !validSkillName(name) {
			WriteValidation(w, "name must be lowercase words with hyphens")
			return
		}
		var body skillUpdateBody
		if !DecodeJSON(w, request, &body) {
			return
		}
		description := oneLine(body.Description)
		if description == "" || utf8.RuneCountInString(description) > 500 {
			WriteValidation(w, "description must be between 1 and 500 characters")
			return
		}
		content := strings.TrimSpace(body.Content)
		if content == "" || utf8.RuneCountInString(content) > 100000 {
			WriteValidation(w, "content must be between 1 and 100000 characters")
			return
		}
		if utf8.RuneCountInString(body.Source) > 1000 {
			WriteValidation(w, "source must be at most 1000 characters")
			return
		}
		if err := service.Save(name, skills.SkillUpdate{
			SkillContent: skills.SkillContent{Description: description, Content: content},
			Source:       body.Source,
		}); err != nil {
			WriteError(w, http.StatusInternalServerError, err.Error())
			return
		}
		w.WriteHeader(http.StatusNoContent)
	})

	r.Handle(http.MethodPut, "/skills/{name}/status", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body skillStatusBody
		if !DecodeJSON(w, request, &body) {
			return
		}
		if err := service.SetEnabled(params["name"], body.Enabled); err != nil {
			writeSkillError(w, err)
			return
		}
		w.WriteHeader(http.StatusNoContent)
	})

	r.Handle(http.MethodDelete, "/skills/{name}", func(w http.ResponseWriter, request *http.Request, params Params) {
		if err := service.Delete(params["name"]); err != nil {
			writeSkillError(w, err)
			return
		}
		w.WriteHeader(http.StatusNoContent)
	})
	return r
}

func validSkillName(name string) bool {
	return len(name) <= 64 && skillNamePattern.MatchString(name)
}

func writeSkillError(w http.ResponseWriter, err error) {
	switch typed := err.(type) {
	case *skills.SkillNotFoundError:
		WriteError(w, http.StatusNotFound, "Skill not found")
	case *skills.SkillImportError:
		WriteError(w, http.StatusBadGateway, typed.Message)
	default:
		WriteError(w, http.StatusInternalServerError, err.Error())
	}
}
