package router

import (
	"net/http"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/settings"
	"github.com/gin-gonic/gin"
)

type providerCreate struct {
	Name   string `json:"name"`
	Type   string `json:"type"`
	APIURL string `json:"api_url"`
	APIKey string `json:"api_key"`
}

type providerUpdate struct {
	Type   string  `json:"type"`
	APIURL string  `json:"api_url"`
	APIKey *string `json:"api_key"`
}

// AddProviderRoutes adds the LLM providers' routes. A provider's key is only written,
// never returned.
func AddProviderRoutes(r gin.IRoutes, service *settings.SettingsService) {
	r.POST("/config/providers", func(c *gin.Context) {
		var body providerCreate
		if !DecodeJSON(c, &body) {
			return
		}
		provider := settings.LLMProvider{
			Name:   strings.TrimSpace(body.Name),
			Type:   strings.TrimSpace(body.Type),
			APIURL: strings.TrimSpace(body.APIURL),
			APIKey: strings.TrimSpace(body.APIKey),
		}
		if provider.Type == "" {
			provider.Type = settings.ProviderOpenAI
		}
		writeProviderResult(c, service.AddProvider(provider), http.StatusCreated)
	})

	r.PUT("/config/providers/:name", func(c *gin.Context) {
		var body providerUpdate
		if !DecodeJSON(c, &body) {
			return
		}
		update := settings.LLMProviderUpdate{Type: strings.TrimSpace(body.Type), APIURL: strings.TrimSpace(body.APIURL)}
		if body.APIKey != nil {
			key := strings.TrimSpace(*body.APIKey)
			if key == "" {
				WriteValidation(c, "api_key must not be empty")
				return
			}
			update.APIKey = &key
		}
		writeProviderResult(c, service.UpdateProvider(c.Param("name"), update), http.StatusNoContent)
	})

	r.DELETE("/config/providers/:name", func(c *gin.Context) {
		writeProviderResult(c, service.DeleteProvider(c.Param("name")), http.StatusNoContent)
	})
}

func writeProviderResult(c *gin.Context, err error, status int) {
	switch typed := err.(type) {
	case nil:
		c.Status(status)
	case *settings.SettingsError:
		WriteError(c, http.StatusUnprocessableEntity, typed.Message)
	case *settings.NotFoundError:
		WriteError(c, http.StatusNotFound, typed.Message)
	default:
		WriteInternalError(c, err)
	}
}
