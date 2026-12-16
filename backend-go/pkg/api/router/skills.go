package router

import (
	"net/http"

	"github.com/danangan/capri/backend-go/pkg/skills"
	"github.com/gin-gonic/gin"
)

type skillFolderBody struct {
	Path string `json:"path"`
}

const maxFolderPath = 4096

// AddSkillRoutes serves /skills and /skill-folders. A folder's path is in the query
// or body, since it has slashes.
func AddSkillRoutes(r gin.IRoutes, service *skills.SkillService) {
	r.GET("/skills", func(c *gin.Context) {
		list, err := service.ListSkills()
		if err != nil {
			WriteInternalError(c, err)
			return
		}
		WriteJSON(c, http.StatusOK, list)
	})

	r.GET("/skill-folders", func(c *gin.Context) {
		folders, err := service.ListFolders()
		if err != nil {
			WriteInternalError(c, err)
			return
		}
		WriteJSON(c, http.StatusOK, folders)
	})

	r.POST("/skill-folders", func(c *gin.Context) {
		var body skillFolderBody
		if !DecodeJSON(c, &body) {
			return
		}
		if body.Path == "" || len(body.Path) > maxFolderPath {
			WriteValidation(c, "path must be between 1 and 4096 characters")
			return
		}
		result, err := service.AddFolder(body.Path)
		if err != nil {
			writeSkillError(c, err)
			return
		}
		WriteJSON(c, http.StatusOK, result)
	})

	r.DELETE("/skill-folders", func(c *gin.Context) {
		path := c.Query("path")
		if path == "" || len(path) > maxFolderPath {
			WriteValidation(c, "path must be between 1 and 4096 characters")
			return
		}
		if err := service.RemoveFolder(path); err != nil {
			writeSkillError(c, err)
			return
		}
		c.Status(http.StatusNoContent)
	})

	r.POST("/skill-folders/rescan", func(c *gin.Context) {
		results, err := service.Rescan()
		if err != nil {
			WriteInternalError(c, err)
			return
		}
		WriteJSON(c, http.StatusOK, results)
	})
}

func writeSkillError(c *gin.Context, err error) {
	switch typed := err.(type) {
	case *skills.FolderNotFoundError:
		WriteError(c, http.StatusNotFound, "Skill folder not found")
	case *skills.InvalidFolderError:
		WriteValidation(c, typed.Message)
	default:
		WriteInternalError(c, err)
	}
}
