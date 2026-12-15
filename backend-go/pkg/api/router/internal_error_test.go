package router

import (
	"bytes"
	"encoding/json"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/agent_secret"
	"github.com/danangan/capri/backend-go/pkg/api_integration"
	"github.com/danangan/capri/backend-go/pkg/chats"
	"github.com/danangan/capri/backend-go/pkg/settings"
	"github.com/danangan/capri/backend-go/pkg/skills"
	"github.com/danangan/capri/backend-go/pkg/tasks"
	"github.com/danangan/capri/backend-go/pkg/usage"
	"github.com/gin-gonic/gin"
)

// An unexpected failure, such as a closed database, must answer with the generic message
// instead of echoing the error, which may name a path, a query or a driver message.
func TestUnexpectedFailuresDoNotEchoInternalErrors(t *testing.T) {
	cases := []struct {
		name   string
		method string
		path   string
		body   string
		build  func(t *testing.T) *gin.Engine
	}{
		{"task list", http.MethodGet, "/tasks", "", failingTasksRouter},
		{"task create", http.MethodPost, "/tasks", `{"instruction":"Do it","model":"gpt-5"}`, failingTasksRouter},
		{"chat list", http.MethodGet, "/chats", "", func(t *testing.T) *gin.Engine {
			store, err := chats.NewChatStore(filepath.Join(t.TempDir(), "chats.db"))
			if err != nil {
				t.Fatal(err)
			}
			service := chats.NewChatService(store, nil, nil, nil, nil, nil, nil, nil, false)
			t.Cleanup(service.Close)
			router := serve(func(r gin.IRoutes) { AddChatRoutes(r, service) })
			_ = store.Engine.Close()
			return router
		}},
		{"settings", http.MethodPut, "/config/agent", `{"default_model":"gpt-4o","context_windows":{}}`, func(t *testing.T) *gin.Engine {
			store, err := settings.OpenUserConfigStore(filepath.Join(t.TempDir(), "settings.db"))
			if err != nil {
				t.Fatal(err)
			}
			router := serve(func(r gin.IRoutes) { AddConfigRoutes(r, settings.NewSettingsService(store)) })
			_ = store.Engine.Close()
			return router
		}},
		{"skills", http.MethodGet, "/skills", "", func(t *testing.T) *gin.Engine {
			store, err := skills.NewSkillStore(filepath.Join(t.TempDir(), "skills.db"))
			if err != nil {
				t.Fatal(err)
			}
			router := serve(func(r gin.IRoutes) { AddSkillRoutes(r, skills.NewSkillService(store)) })
			_ = store.Engine.Close()
			return router
		}},
		{"api integrations", http.MethodGet, "/api-integrations", "", func(t *testing.T) *gin.Engine {
			path := filepath.Join(t.TempDir(), "integrations.db")
			cipher, err := settings.OpenCipher(path)
			if err != nil {
				t.Fatal(err)
			}
			store, err := api_integration.NewApiIntegrationStore(path, cipher)
			if err != nil {
				t.Fatal(err)
			}
			router := serve(func(r gin.IRoutes) { AddApiIntegrationRoutes(r, api_integration.NewApiIntegrationService(store)) })
			_ = store.Engine.Close()
			return router
		}},
		{"secrets", http.MethodGet, "/secrets", "", func(t *testing.T) *gin.Engine {
			path := filepath.Join(t.TempDir(), "secrets.db")
			cipher, err := settings.OpenCipher(path)
			if err != nil {
				t.Fatal(err)
			}
			store, err := agent_secret.NewAgentSecretStore(path, cipher)
			if err != nil {
				t.Fatal(err)
			}
			router := serve(func(r gin.IRoutes) { AddAgentSecretRoutes(r, agent_secret.NewAgentSecretService(store)) })
			_ = store.Engine.Close()
			return router
		}},
		{"pinned order", http.MethodPut, "/pinned/order", `{"items":[{"kind":"chat","id":"chat-1"}]}`, func(t *testing.T) *gin.Engine {
			path := filepath.Join(t.TempDir(), "pinned.db")
			chatStore, err := chats.NewChatStore(path)
			if err != nil {
				t.Fatal(err)
			}
			taskStore, err := tasks.NewTaskStore(path)
			if err != nil {
				t.Fatal(err)
			}
			router := serve(func(r gin.IRoutes) { AddPinnedRoutes(r, chatStore, taskStore) })
			_ = chatStore.Engine.Close()
			return router
		}},
		{"usage", http.MethodGet, "/usage", "", func(t *testing.T) *gin.Engine {
			store, err := usage.NewStore(filepath.Join(t.TempDir(), "usage.db"))
			if err != nil {
				t.Fatal(err)
			}
			router := serve(func(r gin.IRoutes) { AddUsageRoutes(r, usage.NewUsageService(store)) })
			_ = store.Engine.Close()
			return router
		}},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			router := testCase.build(t)
			recorder := httptest.NewRecorder()
			request := httptest.NewRequest(testCase.method, testCase.path, strings.NewReader(testCase.body))
			router.ServeHTTP(recorder, request)
			if recorder.Code != http.StatusInternalServerError {
				t.Fatalf("status = %d, body = %s", recorder.Code, recorder.Body.String())
			}
			var parsed struct{ Detail string }
			if err := json.Unmarshal(recorder.Body.Bytes(), &parsed); err != nil {
				t.Fatalf("decode body: %v", err)
			}
			if parsed.Detail != InternalErrorMessage {
				t.Fatalf("detail = %q, want %q", parsed.Detail, InternalErrorMessage)
			}
			for _, leak := range []string{"database is closed", "SELECT", "sql:", string(filepath.Separator)} {
				if strings.Contains(recorder.Body.String(), leak) {
					t.Fatalf("body echoes %q: %s", leak, recorder.Body.String())
				}
			}
		})
	}
}

// The error still has to reach the log, or the generic response would hide it from
// whoever debugs the failure.
func TestUnexpectedFailuresAreLogged(t *testing.T) {
	var logged bytes.Buffer
	previous := slog.Default()
	slog.SetDefault(slog.New(slog.NewTextHandler(&logged, nil)))
	t.Cleanup(func() { slog.SetDefault(previous) })

	recorder := httptest.NewRecorder()
	failingTasksRouter(t).ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/tasks", nil))
	if recorder.Code != http.StatusInternalServerError {
		t.Fatalf("status = %d, body = %s", recorder.Code, recorder.Body.String())
	}
	for _, want := range []string{"database is closed", "path=/tasks"} {
		if !strings.Contains(logged.String(), want) {
			t.Fatalf("log = %q, want it to contain %q", logged.String(), want)
		}
	}
}

// Known, user-actionable errors keep their own status and message.
func TestKnownErrorsKeepTheirMessages(t *testing.T) {
	recorder := httptest.NewRecorder()
	newTasksRouter(t).ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/tasks/does-not-exist", nil))
	if recorder.Code != http.StatusNotFound {
		t.Fatalf("status = %d, body = %s", recorder.Code, recorder.Body.String())
	}
	var parsed struct{ Detail string }
	if err := json.Unmarshal(recorder.Body.Bytes(), &parsed); err != nil {
		t.Fatalf("decode body: %v", err)
	}
	if parsed.Detail != "Task not found" {
		t.Fatalf("detail = %q, want Task not found", parsed.Detail)
	}
}

// failingTasksRouter has a closed database, so every query fails unexpectedly.
func failingTasksRouter(t *testing.T) *gin.Engine {
	t.Helper()
	path := filepath.Join(t.TempDir(), "tasks.db")
	taskStore, err := tasks.NewTaskStore(path)
	if err != nil {
		t.Fatal(err)
	}
	runStore, err := tasks.NewRunStore(path)
	if err != nil {
		t.Fatal(err)
	}
	router := serve(func(r gin.IRoutes) { AddTaskRoutes(r, tasks.NewTaskService(taskStore, runStore)) })
	_ = taskStore.Engine.Close()
	return router
}
