package router

import (
	"net/http"

	"github.com/danangan/capri/backend-go/pkg/git"
	"github.com/gin-gonic/gin"
)

// AddRepositoryRoutes lists the GitHub repositories the token can use.
func AddRepositoryRoutes(r gin.IRoutes, gitClient *git.GitHubHelper) {
	r.GET("/repos", func(c *gin.Context) {
		repos, err := gitClient.ListRepositories()
		if err != nil {
			WriteError(c, http.StatusBadGateway, "Could not list repositories: "+err.Error())
			return
		}
		WriteJSON(c, http.StatusOK, repos)
	})
}
