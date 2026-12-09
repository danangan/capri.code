package router

import (
	"net/http"
	"net/url"
	"strings"

	"github.com/danangrahma/capri-backend-go/internal/capri/core/api_integration"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/db"
)

type apiIntegrationCreate struct {
	Name        string `json:"name"`
	Description string `json:"description"`
	AuthMethod  string `json:"auth_method"`
	BaseURL     string `json:"base_url"`
	Secret      string `json:"secret"`
}

// CreateApiIntegrationRouter mirrors api/router/api_integrations.py.
func CreateApiIntegrationRouter(service *api_integration.ApiIntegrationService) *Router {
	r := New()
	r.Handle(http.MethodGet, "/api-integrations", func(w http.ResponseWriter, request *http.Request, params Params) {
		integrations, err := service.ListIntegrations()
		if err != nil {
			WriteError(w, http.StatusInternalServerError, err.Error())
			return
		}
		WriteJSON(w, http.StatusOK, integrations)
	})

	r.Handle(http.MethodPost, "/api-integrations", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body apiIntegrationCreate
		if !DecodeJSON(w, request, &body) {
			return
		}
		name := strings.TrimSpace(body.Name)
		description := strings.TrimSpace(body.Description)
		if name == "" || len(name) > 100 {
			WriteValidation(w, "name must be between 1 and 100 characters")
			return
		}
		if description == "" || len(description) > 2000 {
			WriteValidation(w, "description must be between 1 and 2000 characters")
			return
		}
		authMethod := body.AuthMethod
		if authMethod == "" {
			authMethod = api_integration.BearerToken
		}
		if authMethod != api_integration.BearerToken {
			WriteValidation(w, "auth_method must be bearer_token")
			return
		}
		baseURL := strings.TrimSpace(body.BaseURL)
		if len(baseURL) > 2000 {
			WriteValidation(w, "base_url must be at most 2000 characters")
			return
		}
		parsed, err := url.Parse(baseURL)
		if err != nil || (parsed.Scheme != "http" && parsed.Scheme != "https") ||
			parsed.Hostname() == "" || parsed.User != nil || parsed.RawQuery != "" || parsed.Fragment != "" {
			WriteValidation(w, "base_url must be an http or https URL without credentials, a query or a fragment")
			return
		}
		baseURL = strings.TrimRight(baseURL, "/")

		secret := strings.TrimSpace(body.Secret)
		if secret == "" || len(secret) > 20000 || strings.ContainsAny(secret, "\r\n") {
			WriteValidation(w, "secret must be one line of up to 20,000 characters")
			return
		}
		created, err := service.Create(api_integration.NewApiIntegration{
			Name: name, Description: description, AuthMethod: authMethod,
			BaseURL: baseURL, Secret: secret,
		})
		if err != nil {
			if _, duplicate := err.(*api_integration.DuplicateNameError); duplicate {
				WriteError(w, http.StatusConflict, "Another API integration has this name")
				return
			}
			WriteError(w, http.StatusInternalServerError, err.Error())
			return
		}
		WriteJSON(w, http.StatusCreated, created)
	})

	r.Handle(http.MethodDelete, "/api-integrations/{integration_id}", func(w http.ResponseWriter, request *http.Request, params Params) {
		err := service.Delete(params["integration_id"])
		if err != nil {
			if _, missing := err.(*api_integration.ApiIntegrationNotFoundError); missing {
				WriteError(w, http.StatusNotFound, "API integration not found")
				return
			}
			WriteError(w, http.StatusInternalServerError, err.Error())
			return
		}
		w.WriteHeader(http.StatusNoContent)
	})
	return r
}

var _ = db.Bool
