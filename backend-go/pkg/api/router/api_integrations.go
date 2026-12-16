package router

import (
	"net/http"
	"net/url"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/api_integration"
	"github.com/gin-gonic/gin"
)

type apiIntegrationCreate struct {
	Name        string `json:"name"`
	Description string `json:"description"`
	AuthMethod  string `json:"auth_method"`
	BaseURL     string `json:"base_url"`
	Secret      string `json:"secret"`
}

// AddApiIntegrationRoutes serves /api-integrations.
func AddApiIntegrationRoutes(r gin.IRoutes, service *api_integration.ApiIntegrationService) {
	r.GET("/api-integrations", func(c *gin.Context) {
		integrations, err := service.ListIntegrations()
		if err != nil {
			WriteInternalError(c, err)
			return
		}
		WriteJSON(c, http.StatusOK, integrations)
	})

	r.POST("/api-integrations", func(c *gin.Context) {
		var body apiIntegrationCreate
		if !DecodeJSON(c, &body) {
			return
		}
		name := strings.TrimSpace(body.Name)
		description := strings.TrimSpace(body.Description)
		if name == "" || len(name) > 100 {
			WriteValidation(c, "name must be between 1 and 100 characters")
			return
		}
		if description == "" || len(description) > 2000 {
			WriteValidation(c, "description must be between 1 and 2000 characters")
			return
		}
		authMethod := body.AuthMethod
		if authMethod == "" {
			authMethod = api_integration.BearerToken
		}
		if authMethod != api_integration.BearerToken {
			WriteValidation(c, "auth_method must be bearer_token")
			return
		}
		baseURL := strings.TrimSpace(body.BaseURL)
		if len(baseURL) > 2000 {
			WriteValidation(c, "base_url must be at most 2000 characters")
			return
		}
		parsed, err := url.Parse(baseURL)
		if err != nil || (parsed.Scheme != "http" && parsed.Scheme != "https") ||
			parsed.Hostname() == "" || parsed.User != nil || parsed.RawQuery != "" || parsed.Fragment != "" {
			WriteValidation(c, "base_url must be an http or https URL without credentials, a query or a fragment")
			return
		}
		baseURL = strings.TrimRight(baseURL, "/")

		secret := strings.TrimSpace(body.Secret)
		if secret == "" || len(secret) > 20000 || strings.ContainsAny(secret, "\r\n") {
			WriteValidation(c, "secret must be one line of up to 20,000 characters")
			return
		}
		created, err := service.Create(api_integration.NewApiIntegration{
			Name: name, Description: description, AuthMethod: authMethod,
			BaseURL: baseURL, Secret: secret,
		})
		if err != nil {
			if _, duplicate := err.(*api_integration.DuplicateNameError); duplicate {
				WriteError(c, http.StatusConflict, "Another API integration has this name")
				return
			}
			WriteInternalError(c, err)
			return
		}
		WriteJSON(c, http.StatusCreated, created)
	})

	r.DELETE("/api-integrations/:integration_id", func(c *gin.Context) {
		err := service.Delete(c.Param("integration_id"))
		if err != nil {
			if _, missing := err.(*api_integration.ApiIntegrationNotFoundError); missing {
				WriteError(c, http.StatusNotFound, "API integration not found")
				return
			}
			WriteInternalError(c, err)
			return
		}
		c.Status(http.StatusNoContent)
	})
}
