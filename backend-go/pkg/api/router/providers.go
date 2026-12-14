package router

import (
	"net/http"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/settings"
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
func AddProviderRoutes(r *Router, service *settings.SettingsService) {
	r.Handle(http.MethodPost, "/config/providers", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body providerCreate
		if !DecodeJSON(w, request, &body) {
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
		writeProviderResult(w, request, service.AddProvider(provider), http.StatusCreated)
	})

	r.Handle(http.MethodPut, "/config/providers/{name}", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body providerUpdate
		if !DecodeJSON(w, request, &body) {
			return
		}
		update := settings.LLMProviderUpdate{Type: strings.TrimSpace(body.Type), APIURL: strings.TrimSpace(body.APIURL)}
		if body.APIKey != nil {
			key := strings.TrimSpace(*body.APIKey)
			if key == "" {
				WriteValidation(w, "api_key must not be empty")
				return
			}
			update.APIKey = &key
		}
		writeProviderResult(w, request, service.UpdateProvider(params["name"], update), http.StatusNoContent)
	})

	r.Handle(http.MethodDelete, "/config/providers/{name}", func(w http.ResponseWriter, request *http.Request, params Params) {
		writeProviderResult(w, request, service.DeleteProvider(params["name"]), http.StatusNoContent)
	})
}

func writeProviderResult(w http.ResponseWriter, request *http.Request, err error, status int) {
	switch typed := err.(type) {
	case nil:
		w.WriteHeader(status)
	case *settings.SettingsError:
		WriteError(w, http.StatusUnprocessableEntity, typed.Message)
	case *settings.NotFoundError:
		WriteError(w, http.StatusNotFound, typed.Message)
	default:
		WriteInternalError(w, request, err)
	}
}
