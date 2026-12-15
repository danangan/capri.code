package router

import (
	"net/http"
	"regexp"
	"strings"
	"unicode/utf8"

	"github.com/danangan/capri/backend-go/pkg/agent_secret"
	"github.com/gin-gonic/gin"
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

// AddAgentSecretRoutes serves /secrets.
func AddAgentSecretRoutes(r gin.IRoutes, service *agent_secret.AgentSecretService) {
	r.GET("/secrets", func(c *gin.Context) {
		secrets, err := service.ListSecrets()
		if err != nil {
			WriteInternalError(c, err)
			return
		}
		WriteJSON(c, http.StatusOK, secrets)
	})

	r.POST("/secrets", func(c *gin.Context) {
		var body agentSecretCreate
		if !DecodeJSON(c, &body) {
			return
		}
		secret, ok := parseAgentSecret(c, body.Name, body.Description)
		if !ok {
			return
		}
		value := strings.TrimSpace(body.Value)
		if value == "" || len(value) > 20000 || strings.ContainsAny(value, "\x00\r\n") {
			WriteValidation(c, "value must be one line of up to 20,000 characters")
			return
		}
		created, err := service.Create(agent_secret.NewAgentSecret{
			Name: secret.Name, Description: secret.Description, Value: value,
		})
		if err != nil {
			writeAgentSecretError(c, err)
			return
		}
		WriteJSON(c, http.StatusCreated, created)
	})

	r.PUT("/secrets/:secret_id", func(c *gin.Context) {
		var body agentSecretUpdate
		if !DecodeJSON(c, &body) {
			return
		}
		secret, ok := parseAgentSecret(c, body.Name, body.Description)
		if !ok {
			return
		}
		update := agent_secret.AgentSecretUpdate{Name: secret.Name, Description: secret.Description}
		if body.Value != nil {
			value := strings.TrimSpace(*body.Value)
			if value == "" || len(value) > 20000 || strings.ContainsAny(value, "\x00\r\n") {
				WriteValidation(c, "value must be one line of up to 20,000 characters")
				return
			}
			update.Value = &value
		}
		updated, err := service.Update(c.Param("secret_id"), update)
		if err != nil {
			writeAgentSecretError(c, err)
			return
		}
		WriteJSON(c, http.StatusOK, updated)
	})

	r.DELETE("/secrets/:secret_id", func(c *gin.Context) {
		if err := service.Delete(c.Param("secret_id")); err != nil {
			writeAgentSecretError(c, err)
			return
		}
		c.Status(http.StatusNoContent)
	})
}

type checkedSecret struct {
	Name        string
	Description string
}

func parseAgentSecret(c *gin.Context, rawName, rawDescription string) (checkedSecret, bool) {
	name := strings.TrimSpace(rawName)
	if !secretNamePattern.MatchString(name) {
		WriteValidation(c, "name must be an environment variable's name, such as OPENAI_API_KEY, of up to 128 characters")
		return checkedSecret{}, false
	}
	description := oneLine(rawDescription)
	if description == "" || utf8.RuneCountInString(description) > 500 {
		WriteValidation(c, "description must be between 1 and 500 characters")
		return checkedSecret{}, false
	}
	return checkedSecret{Name: name, Description: description}, true
}

func writeAgentSecretError(c *gin.Context, err error) {
	switch err.(type) {
	case *agent_secret.AgentSecretNotFoundError:
		WriteError(c, http.StatusNotFound, "Secret not found")
	case *agent_secret.DuplicateNameError:
		WriteError(c, http.StatusConflict, "Another secret has this name")
	default:
		WriteInternalError(c, err)
	}
}

func oneLine(text string) string {
	return strings.Join(strings.Fields(text), " ")
}
