package router

import (
	"net/http"
	"regexp"
	"strings"
	"unicode/utf8"

	"github.com/danangan/capri/backend-go/pkg/agent_secret"
)

// An environment variable's name: a letter or an underscore, then letters, digits and
// underscores.
var secretNamePattern = regexp.MustCompile(`^[A-Za-z_][A-Za-z0-9_]{0,127}$`)

type agentSecretCreate struct {
	Name        string `json:"name"`
	Description string `json:"description"`
	Value       string `json:"value"`
}

type agentSecretUpdate struct {
	Name        string  `json:"name"`
	Description string  `json:"description"`
	Value       *string `json:"value"`
}

// CreateAgentSecretRouter serves /secrets.
func CreateAgentSecretRouter(service *agent_secret.AgentSecretService) *Router {
	r := New()
	r.Handle(http.MethodGet, "/secrets", func(w http.ResponseWriter, request *http.Request, params Params) {
		secrets, err := service.ListSecrets()
		if err != nil {
			WriteInternalError(w, request, err)
			return
		}
		WriteJSON(w, http.StatusOK, secrets)
	})

	r.Handle(http.MethodPost, "/secrets", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body agentSecretCreate
		if !DecodeJSON(w, request, &body) {
			return
		}
		secret, ok := parseAgentSecret(w, body.Name, body.Description)
		if !ok {
			return
		}
		value := strings.TrimSpace(body.Value)
		if value == "" || len(value) > 20000 || strings.ContainsAny(value, "\x00\r\n") {
			WriteValidation(w, "value must be one line of up to 20,000 characters")
			return
		}
		created, err := service.Create(agent_secret.NewAgentSecret{
			Name: secret.Name, Description: secret.Description, Value: value,
		})
		if err != nil {
			writeAgentSecretError(w, request, err)
			return
		}
		WriteJSON(w, http.StatusCreated, created)
	})

	r.Handle(http.MethodPut, "/secrets/{secret_id}", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body agentSecretUpdate
		if !DecodeJSON(w, request, &body) {
			return
		}
		secret, ok := parseAgentSecret(w, body.Name, body.Description)
		if !ok {
			return
		}
		update := agent_secret.AgentSecretUpdate{Name: secret.Name, Description: secret.Description}
		if body.Value != nil {
			value := strings.TrimSpace(*body.Value)
			if value == "" || len(value) > 20000 || strings.ContainsAny(value, "\x00\r\n") {
				WriteValidation(w, "value must be one line of up to 20,000 characters")
				return
			}
			update.Value = &value
		}
		updated, err := service.Update(params["secret_id"], update)
		if err != nil {
			writeAgentSecretError(w, request, err)
			return
		}
		WriteJSON(w, http.StatusOK, updated)
	})

	r.Handle(http.MethodDelete, "/secrets/{secret_id}", func(w http.ResponseWriter, request *http.Request, params Params) {
		if err := service.Delete(params["secret_id"]); err != nil {
			writeAgentSecretError(w, request, err)
			return
		}
		w.WriteHeader(http.StatusNoContent)
	})
	return r
}

type checkedSecret struct {
	Name        string
	Description string
}

func parseAgentSecret(w http.ResponseWriter, rawName, rawDescription string) (checkedSecret, bool) {
	name := strings.TrimSpace(rawName)
	if !secretNamePattern.MatchString(name) {
		WriteValidation(w, "name must be an environment variable's name, such as OPENAI_API_KEY, of up to 128 characters")
		return checkedSecret{}, false
	}
	description := oneLine(rawDescription)
	if description == "" || utf8.RuneCountInString(description) > 500 {
		WriteValidation(w, "description must be between 1 and 500 characters")
		return checkedSecret{}, false
	}
	return checkedSecret{Name: name, Description: description}, true
}

func writeAgentSecretError(w http.ResponseWriter, request *http.Request, err error) {
	switch err.(type) {
	case *agent_secret.AgentSecretNotFoundError:
		WriteError(w, http.StatusNotFound, "Secret not found")
	case *agent_secret.DuplicateNameError:
		WriteError(w, http.StatusConflict, "Another secret has this name")
	default:
		WriteInternalError(w, request, err)
	}
}

func oneLine(text string) string {
	return strings.Join(strings.Fields(text), " ")
}
