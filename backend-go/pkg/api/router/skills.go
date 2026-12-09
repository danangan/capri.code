package router

import (
	"net/http"

	"github.com/danangan/capri/backend-go/pkg/skills"
)

type skillFolderBody struct {
	Path string `json:"path"`
}

const maxFolderPath = 4096

// CreateSkillRouter serves /skills and /skill-folders. A folder's path is in the query
// or body, since it has slashes.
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

	r.Handle(http.MethodGet, "/skill-folders", func(w http.ResponseWriter, request *http.Request, params Params) {
		folders, err := service.ListFolders()
		if err != nil {
			WriteError(w, http.StatusInternalServerError, err.Error())
			return
		}
		WriteJSON(w, http.StatusOK, folders)
	})

	r.Handle(http.MethodPost, "/skill-folders", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body skillFolderBody
		if !DecodeJSON(w, request, &body) {
			return
		}
		if body.Path == "" || len(body.Path) > maxFolderPath {
			WriteValidation(w, "path must be between 1 and 4096 characters")
			return
		}
		result, err := service.AddFolder(body.Path)
		if err != nil {
			writeSkillError(w, err)
			return
		}
		WriteJSON(w, http.StatusOK, result)
	})

	r.Handle(http.MethodDelete, "/skill-folders", func(w http.ResponseWriter, request *http.Request, params Params) {
		path := request.URL.Query().Get("path")
		if path == "" || len(path) > maxFolderPath {
			WriteValidation(w, "path must be between 1 and 4096 characters")
			return
		}
		if err := service.RemoveFolder(path); err != nil {
			writeSkillError(w, err)
			return
		}
		w.WriteHeader(http.StatusNoContent)
	})

	r.Handle(http.MethodPost, "/skill-folders/rescan", func(w http.ResponseWriter, request *http.Request, params Params) {
		results, err := service.Rescan()
		if err != nil {
			WriteError(w, http.StatusInternalServerError, err.Error())
			return
		}
		WriteJSON(w, http.StatusOK, results)
	})
	return r
}

func writeSkillError(w http.ResponseWriter, err error) {
	switch typed := err.(type) {
	case *skills.FolderNotFoundError:
		WriteError(w, http.StatusNotFound, "Skill folder not found")
	case *skills.InvalidFolderError:
		WriteValidation(w, typed.Message)
	default:
		WriteError(w, http.StatusInternalServerError, err.Error())
	}
}
