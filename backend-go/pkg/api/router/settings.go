package router

import (
	"net/http"
	"regexp"
	"strings"
	"time"

	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/settings"
)

var apiURLPattern = regexp.MustCompile(`^https?://\S+$`)

type llmConfigPublic struct {
	APIURL string `json:"api_url"`
}

type sandboxConfig struct {
	Enabled bool `json:"enabled"`
}

type updaterConfig struct {
	Enabled       bool       `json:"enabled"`
	LastCheckedAt *time.Time `json:"last_checked_at"`
}

type quitWarningConfig struct {
	Disabled bool `json:"disabled"`
}

type agentConfig struct {
	DefaultModel   *string        `json:"default_model"`
	ContextWindows map[string]int `json:"context_windows"`
}

type workerConfig struct {
	MaxConcurrentRuns int `json:"max_concurrent_runs"`
}

type workerConfigUpdate struct {
	MaxConcurrentRuns int `json:"max_concurrent_runs"`
}

// githubConfigPublic is there once a token is saved. The token itself is never returned.
type githubConfigPublic struct {
	SignatureIDs bool `json:"signature_ids"`
}

type userConfigPublic struct {
	LLM         *llmConfigPublic    `json:"llm"`
	GitHub      *githubConfigPublic `json:"github"`
	Sandbox     sandboxConfig       `json:"sandbox"`
	Agent       agentConfig         `json:"agent"`
	Worker      workerConfig        `json:"worker"`
	Updater     updaterConfig       `json:"updater"`
	QuitWarning quitWarningConfig   `json:"quit_warning"`
}

type llmConfigUpdate struct {
	APIURL string  `json:"api_url"`
	APIKey *string `json:"api_key"`
}

type githubConfigUpdate struct {
	APIToken     *string `json:"api_token"`
	SignatureIDs *bool   `json:"signature_ids"`
}

type agentConfigUpdate struct {
	DefaultModel   *string        `json:"default_model"`
	ContextWindows map[string]int `json:"context_windows"`
}

type modelList struct {
	Default *string  `json:"default"`
	Models  []string `json:"models"`
	Error   *string  `json:"error"`
	Problem *string  `json:"problem"`
}

type contextWindows struct {
	Detected map[string]int `json:"detected"`
	Default  int            `json:"default"`
}

func CreateConfigRouter(service *settings.SettingsService) *Router {
	r := New()
	r.Handle(http.MethodGet, "/config", func(w http.ResponseWriter, request *http.Request, params Params) {
		config := service.GetConfig()
		WriteJSON(w, http.StatusOK, publicConfig(config))
	})

	r.Handle(http.MethodPut, "/config/llm", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body llmConfigUpdate
		if !DecodeJSON(w, request, &body) {
			return
		}
		url := strings.TrimSpace(body.APIURL)
		if !apiURLPattern.MatchString(url) {
			WriteValidation(w, "api_url must be an http or https URL")
			return
		}
		if body.APIKey != nil {
			key := strings.TrimSpace(*body.APIKey)
			if key == "" {
				WriteValidation(w, "api_key must not be empty")
				return
			}
			body.APIKey = &key
		}
		if err := service.UpdateLLM(settings.LLMConfigUpdate{APIURL: url, APIKey: body.APIKey}); err != nil {
			if settingsError, ok := err.(*settings.SettingsError); ok {
				WriteError(w, http.StatusUnprocessableEntity, settingsError.Message)
				return
			}
			WriteError(w, http.StatusInternalServerError, err.Error())
			return
		}
		w.WriteHeader(http.StatusNoContent)
	})

	r.Handle(http.MethodPut, "/config/github", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body githubConfigUpdate
		if !DecodeJSON(w, request, &body) {
			return
		}
		if body.APIToken != nil {
			token := strings.TrimSpace(*body.APIToken)
			if token == "" {
				WriteValidation(w, "api_token must not be empty")
				return
			}
			body.APIToken = &token
		}
		update := settings.GitHubConfigUpdate{APIToken: body.APIToken, SignatureIDs: body.SignatureIDs}
		if err := service.UpdateGitHub(update); err != nil {
			if settingsError, ok := err.(*settings.SettingsError); ok {
				WriteError(w, http.StatusUnprocessableEntity, settingsError.Message)
				return
			}
			WriteError(w, http.StatusInternalServerError, err.Error())
			return
		}
		w.WriteHeader(http.StatusNoContent)
	})

	r.Handle(http.MethodPut, "/config/sandbox", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body sandboxConfig
		if !DecodeJSON(w, request, &body) {
			return
		}
		if err := service.UpdateSandbox(settings.SandboxConfig{Enabled: body.Enabled}); err != nil {
			WriteError(w, http.StatusInternalServerError, err.Error())
			return
		}
		w.WriteHeader(http.StatusNoContent)
	})

	r.Handle(http.MethodPut, "/config/worker", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body workerConfigUpdate
		if !DecodeJSON(w, request, &body) {
			return
		}
		if err := service.UpdateWorker(settings.WorkerConfig{MaxConcurrentRuns: body.MaxConcurrentRuns}); err != nil {
			if settingsError, ok := err.(*settings.SettingsError); ok {
				WriteValidation(w, settingsError.Message)
				return
			}
			WriteError(w, http.StatusInternalServerError, err.Error())
			return
		}
		w.WriteHeader(http.StatusNoContent)
	})

	r.Handle(http.MethodPut, "/config/updater", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body updaterConfig
		if !DecodeJSON(w, request, &body) {
			return
		}
		if err := service.UpdateUpdater(settings.UpdaterConfig{Enabled: body.Enabled}); err != nil {
			WriteError(w, http.StatusInternalServerError, err.Error())
			return
		}
		w.WriteHeader(http.StatusNoContent)
	})

	r.Handle(http.MethodPut, "/config/quit-warning", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body quitWarningConfig
		if !DecodeJSON(w, request, &body) {
			return
		}
		if err := service.UpdateQuitWarning(settings.QuitWarningConfig{Disabled: body.Disabled}); err != nil {
			WriteError(w, http.StatusInternalServerError, err.Error())
			return
		}
		w.WriteHeader(http.StatusNoContent)
	})

	r.Handle(http.MethodPost, "/config/updater/check", func(w http.ResponseWriter, request *http.Request, params Params) {
		check, err := service.CheckUpdater()
		if err != nil {
			WriteError(w, http.StatusInternalServerError, err.Error())
			return
		}
		WriteJSON(w, http.StatusOK, map[string]bool{"check": check})
	})

	r.Handle(http.MethodPut, "/config/agent", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body agentConfigUpdate
		if !DecodeJSON(w, request, &body) {
			return
		}
		if body.DefaultModel != nil {
			model := strings.TrimSpace(*body.DefaultModel)
			if model == "" {
				WriteValidation(w, "default_model must not be empty")
				return
			}
			body.DefaultModel = &model
		}
		windows := map[string]int{}
		for model, window := range body.ContextWindows {
			model = strings.TrimSpace(model)
			if model == "" || window <= 0 {
				WriteValidation(w, "context_windows needs a model and a positive number of tokens")
				return
			}
			windows[model] = window
		}
		if err := service.UpdateAgent(settings.AgentConfig{DefaultModel: body.DefaultModel, ContextWindows: windows}); err != nil {
			WriteError(w, http.StatusInternalServerError, err.Error())
			return
		}
		w.WriteHeader(http.StatusNoContent)
	})
	return r
}

func publicConfig(config settings.UserConfig) userConfigPublic {
	public := userConfigPublic{
		Sandbox:     sandboxConfig{Enabled: config.Sandbox.Enabled},
		Agent:       agentConfig{DefaultModel: config.Agent.DefaultModel, ContextWindows: config.Agent.ContextWindows},
		Worker:      workerConfig{MaxConcurrentRuns: config.Worker.MaxConcurrentRuns},
		Updater:     updaterConfig{Enabled: config.Updater.Enabled, LastCheckedAt: config.Updater.LastCheckedAt},
		QuitWarning: quitWarningConfig{Disabled: config.QuitWarning.Disabled},
	}
	if public.Agent.ContextWindows == nil {
		public.Agent.ContextWindows = map[string]int{}
	}
	if config.LLM != nil {
		public.LLM = &llmConfigPublic{APIURL: config.LLM.APIURL}
	}
	if config.GitHub != nil {
		ids := config.GitHub.SignatureIDs == nil || *config.GitHub.SignatureIDs
		public.GitHub = &githubConfigPublic{SignatureIDs: ids}
	}
	return public
}

// CreateModelRouter lists the LLM server's models and their context windows.
func CreateModelRouter(client *llm.LLMClient, windows *llm.ContextWindowResolver) *Router {
	r := New()
	r.Handle(http.MethodGet, "/models", func(w http.ResponseWriter, request *http.Request, params Params) {
		// Also the health check: it reaches the LLM server with the saved key
		models, err := client.ListModels()
		if err != nil {
			problem := "unreachable"
			if _, notConfigured := err.(*llm.LLMNotConfiguredError); notConfigured {
				problem = "not_configured"
			}
			message := "Could not list models: " + err.Error()
			WriteJSON(w, http.StatusOK, modelList{Models: []string{}, Error: &message, Problem: &problem})
			return
		}
		defaultModel := llm.PickDefaultModel(models, client.GetPreferredModelID())
		var value *string
		if defaultModel != "" {
			value = &defaultModel
		}
		if models == nil {
			models = []string{}
		}
		WriteJSON(w, http.StatusOK, modelList{Default: value, Models: models})
	})
	r.Handle(http.MethodGet, "/models/context-windows", func(w http.ResponseWriter, request *http.Request, params Params) {
		WriteJSON(w, http.StatusOK, contextWindows{
			Detected: windows.Detected(), Default: llm.DefaultContextWindow,
		})
	})
	return r
}
