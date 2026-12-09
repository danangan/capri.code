package router

import (
	"net/http"

	"github.com/danangrahma/capri-backend-go/internal/capri/core/git"
)

// CreateRepositoryRouter lists the GitHub repositories the token can use.
func CreateRepositoryRouter(gitClient *git.GitHubHelper) *Router {
	r := New()
	r.Handle(http.MethodGet, "/repos", func(w http.ResponseWriter, request *http.Request, params Params) {
		repos, err := gitClient.ListRepositories()
		if err != nil {
			WriteError(w, http.StatusBadGateway, "Could not list repositories: "+err.Error())
			return
		}
		WriteJSON(w, http.StatusOK, repos)
	})
	return r
}
