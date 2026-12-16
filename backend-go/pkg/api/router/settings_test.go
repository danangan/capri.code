package router

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/settings"
	"github.com/gin-gonic/gin"
)

func settingsRouter(t *testing.T) (*gin.Engine, *settings.UserConfigStore) {
	t.Helper()
	store, err := settings.OpenUserConfigStore(filepath.Join(t.TempDir(), "settings.db"))
	if err != nil {
		t.Fatal(err)
	}
	service := settings.NewSettingsService(store)
	return serve(func(r gin.IRoutes) { AddConfigRoutes(r, service) }), store
}

func putJSON(t *testing.T, r *gin.Engine, path string, body string) *httptest.ResponseRecorder {
	t.Helper()
	req := httptest.NewRequest(http.MethodPut, path, bytes.NewBufferString(body))
	req.Header.Set("Content-Type", "application/json")
	rec := httptest.NewRecorder()
	r.ServeHTTP(rec, req)
	return rec
}

func TestPutConfigAgentRejectsWhitespaceOnlyDefaultModel(t *testing.T) {
	r, store := settingsRouter(t)

	// Seed a known-good config so we can verify it is unchanged on rejection.
	original := "gpt-4o"
	if err := store.SaveAgent(settings.AgentConfig{DefaultModel: &original, ContextWindows: map[string]int{}}); err != nil {
		t.Fatal(err)
	}

	rec := putJSON(t, r, "/config/agent", `{"default_model":"   ","context_windows":{}}`)
	if rec.Code != http.StatusUnprocessableEntity {
		t.Fatalf("status = %d, body = %s", rec.Code, rec.Body.String())
	}
	var body map[string]any
	if err := json.Unmarshal(rec.Body.Bytes(), &body); err != nil {
		t.Fatalf("decode body: %v", err)
	}
	detail, ok := body["detail"].([]any)
	if !ok || len(detail) == 0 {
		t.Fatalf("detail = %#v", body["detail"])
	}
	first, _ := detail[0].(map[string]any)
	if first["msg"] != "default_model must not be empty" {
		t.Fatalf("detail = %#v", body["detail"])
	}

	got := store.Get().Agent.DefaultModel
	if got == nil || *got != original {
		t.Fatalf("default_model changed after rejected request: %v", got)
	}
}

func TestPutConfigAgentTrimsAndAcceptsDefaultModel(t *testing.T) {
	r, store := settingsRouter(t)

	rec := putJSON(t, r, "/config/agent", `{"default_model":"  gpt-4o-mini  ","context_windows":{}}`)
	if rec.Code != http.StatusNoContent {
		t.Fatalf("status = %d, body = %s", rec.Code, rec.Body.String())
	}

	got := store.Get().Agent.DefaultModel
	if got == nil || *got != "gpt-4o-mini" {
		t.Fatalf("default_model = %v, want trimmed value", got)
	}
}

func TestPutConfigAgentRejectsEmptyDefaultModel(t *testing.T) {
	r, _ := settingsRouter(t)

	rec := putJSON(t, r, "/config/agent", `{"default_model":"","context_windows":{}}`)
	if rec.Code != http.StatusUnprocessableEntity {
		t.Fatalf("status = %d, body = %s", rec.Code, rec.Body.String())
	}
}

func TestPutConfigQuitWarning(t *testing.T) {
	r, store := settingsRouter(t)

	rec := putJSON(t, r, "/config/quit-warning", `{"disabled":true}`)
	if rec.Code != http.StatusNoContent {
		t.Fatalf("status = %d, body = %s", rec.Code, rec.Body.String())
	}
	if !store.Get().QuitWarning.Disabled {
		t.Fatal("quit warning was not saved")
	}
}

// Turning the id lines off is a GitHub setting, and it keeps the token the card saves
// separately.
func TestPutConfigGitHubSignatureIDs(t *testing.T) {
	r, store := settingsRouter(t)
	if err := store.SaveGitHub(settings.GitHubConfig{APIToken: "token"}); err != nil {
		t.Fatal(err)
	}

	rec := putJSON(t, r, "/config/github", `{"signature_ids":false}`)
	if rec.Code != http.StatusNoContent {
		t.Fatalf("status = %d, body = %s", rec.Code, rec.Body.String())
	}
	if store.SignatureIDs() {
		t.Fatal("the id lines were not turned off")
	}
	if saved := store.Get().GitHub; saved == nil || saved.APIToken != "token" {
		t.Fatalf("the token was lost: %+v", saved)
	}

	rec = putJSON(t, r, "/config/github", `{"signature_ids":true}`)
	if rec.Code != http.StatusNoContent {
		t.Fatalf("status = %d, body = %s", rec.Code, rec.Body.String())
	}
	if !store.SignatureIDs() {
		t.Fatal("the id lines were not turned back on")
	}
}

// The API reports the setting the signature is built from, and a token saved on its own
// does not change it.
func TestGetConfigReportsSignatureIDs(t *testing.T) {
	r, store := settingsRouter(t)
	if err := store.SaveGitHub(settings.GitHubConfig{APIToken: "token"}); err != nil {
		t.Fatal(err)
	}

	rec := httptest.NewRecorder()
	r.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/config", nil))
	if !strings.Contains(rec.Body.String(), `"github":{"signature_ids":true}`) {
		t.Fatalf("body = %s", rec.Body.String())
	}

	if rec := putJSON(t, r, "/config/github", `{"signature_ids":false}`); rec.Code != http.StatusNoContent {
		t.Fatalf("status = %d, body = %s", rec.Code, rec.Body.String())
	}
	if rec := putJSON(t, r, "/config/github", `{"api_token":"other"}`); rec.Code != http.StatusNoContent {
		t.Fatalf("status = %d, body = %s", rec.Code, rec.Body.String())
	}
	rec = httptest.NewRecorder()
	r.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/config", nil))
	if !strings.Contains(rec.Body.String(), `"github":{"signature_ids":false}`) {
		t.Fatalf("a token saved later turned the id lines on: %s", rec.Body.String())
	}
}
