package api

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/danangan/capri/backend-go/pkg/agent_secret"
	"github.com/danangan/capri/backend-go/pkg/config"
	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/sandbox"
	"github.com/danangan/capri/backend-go/pkg/security"
	"github.com/danangan/capri/backend-go/pkg/settings"
	"github.com/danangan/capri/backend-go/pkg/tasks"
	"github.com/danangan/capri/backend-go/pkg/worker"
)

const testToken = "0123456789abcdef0123456789abcdef"

type client struct {
	t      *testing.T
	server *httptest.Server
}

func newTestApp(t *testing.T) (*client, config.Config) {
	t.Helper()
	fake := httptest.NewServer(http.HandlerFunc(fakeLLM))
	t.Cleanup(fake.Close)

	configuration := config.Config{
		DataDir:           t.TempDir(),
		DatabasePath:      filepath.Join(t.TempDir(), "data", "test.db"),
		Host:              "127.0.0.1",
		Port:              0,
		AllowedHosts:      []string{"127.0.0.1", "localhost"},
		CORSOriginRegex:   `^https?://(localhost|127\.0\.0\.1)(:\d+)?$`,
		GitHubAuthorName:  "Capri",
		GitHubAuthorEmail: "367173893+capri-bot@users.noreply.github.com",
	}
	app, err := CreateApp(configuration, testToken)
	if err != nil {
		t.Fatalf("create app: %v", err)
	}
	server := httptest.NewServer(app.Handler)
	t.Cleanup(server.Close)
	c := &client{t: t, server: server}
	// The agents call the gateway, so point its endpoint at the fake server directly and
	// save the provider that makes the API list its models.
	if err := llm.SaveEndpoint(configuration.DatabasePath, llm.Endpoint{URL: fake.URL + "/v1", Token: "sk-test"}); err != nil {
		t.Fatalf("save the LLM gateway endpoint: %v", err)
	}
	c.mustStatus(http.MethodPost, "/config/providers", map[string]any{
		"name": "test", "api_url": fake.URL + "/v1", "api_key": "sk-test",
	}, http.StatusCreated)
	c.mustStatus(http.MethodPut, "/config/sandbox", map[string]any{"enabled": false}, http.StatusNoContent)
	return c, configuration
}

func (c *client) request(method, path string, body any) *http.Response {
	c.t.Helper()
	var reader io.Reader
	if body != nil {
		data, err := json.Marshal(body)
		if err != nil {
			c.t.Fatal(err)
		}
		reader = bytes.NewReader(data)
	}
	request, err := http.NewRequest(method, c.server.URL+path, reader)
	if err != nil {
		c.t.Fatal(err)
	}
	request.Header.Set("Content-Type", "application/json")
	request.Header.Set("Authorization", "Bearer "+testToken)
	response, err := http.DefaultClient.Do(request)
	if err != nil {
		c.t.Fatal(err)
	}
	return response
}

func (c *client) mustStatus(method, path string, body any, status int) []byte {
	c.t.Helper()
	response := c.request(method, path, body)
	defer response.Body.Close()
	data, _ := io.ReadAll(response.Body)
	if response.StatusCode != status {
		c.t.Fatalf("%s %s = %d, want %d: %s", method, path, response.StatusCode, status, data)
	}
	return data
}

func (c *client) decode(method, path string, status int, target any) {
	c.t.Helper()
	data := c.mustStatus(method, path, nil, status)
	if err := json.Unmarshal(data, target); err != nil {
		c.t.Fatalf("%s %s: %v: %s", method, path, err, data)
	}
}

func TestAuthIsRequiredExceptForHealth(t *testing.T) {
	c, _ := newTestApp(t)
	response, err := http.Get(c.server.URL + "/healthz")
	if err != nil {
		t.Fatal(err)
	}
	var health map[string]any
	_ = json.NewDecoder(response.Body).Decode(&health)
	response.Body.Close()
	// No gateway runs in these tests
	if response.StatusCode != http.StatusOK || health["llm_gateway"] != false {
		t.Fatalf("healthz = %d %v", response.StatusCode, health)
	}
	response, err = http.Get(c.server.URL + "/config")
	if err != nil {
		t.Fatal(err)
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusUnauthorized {
		t.Fatalf("config without a token = %d", response.StatusCode)
	}
}

func TestChatStreamsAChatCompletionChunkAndSavesIt(t *testing.T) {
	c, _ := newTestApp(t)
	data := c.mustStatus(http.MethodPost, "/chats", map[string]any{
		"message": "[calc]", "model": "test-model",
	}, http.StatusOK)
	stream := string(data)
	for _, want := range []string{`"object":"chat.completion.chunk"`, `"step":"calculator 6*7"`, "Stub reply: calculator returned 42", "data: [DONE]"} {
		if !strings.Contains(stream, want) {
			t.Fatalf("stream is missing %q:\n%s", want, stream)
		}
	}

	var page struct {
		Items []map[string]any `json:"items"`
		Total int              `json:"total"`
	}
	c.decode(http.MethodGet, "/chats", http.StatusOK, &page)
	if page.Total != 1 || len(page.Items) != 1 {
		t.Fatalf("chats = %+v", page)
	}
	chatID := page.Items[0]["id"].(string)

	var chat struct {
		Title    string `json:"title"`
		Messages []struct {
			Role   string   `json:"role"`
			Status string   `json:"status"`
			Steps  []string `json:"steps"`
		} `json:"messages"`
	}
	c.decode(http.MethodGet, "/chats/"+chatID, http.StatusOK, &chat)
	if len(chat.Messages) != 2 {
		t.Fatalf("messages = %+v", chat.Messages)
	}
	if chat.Messages[1].Status != "success" || len(chat.Messages[1].Steps) != 1 {
		t.Fatalf("reply = %+v", chat.Messages[1])
	}

	c.mustStatus(http.MethodPost, "/chats/"+chatID+"/messages", map[string]any{"message": "hello"}, http.StatusOK)
	var renamed struct {
		Title string `json:"title"`
	}
	c.mustStatus(http.MethodPatch, "/chats/"+chatID+"/title", map[string]any{"title": "New title"}, http.StatusOK)
	c.decode(http.MethodGet, "/chats/"+chatID, http.StatusOK, &renamed)
	if renamed.Title != "New title" {
		t.Fatalf("title = %q", renamed.Title)
	}
	c.mustStatus(http.MethodDelete, "/chats/"+chatID, nil, http.StatusNoContent)
	response := c.request(http.MethodGet, "/chats/"+chatID, nil)
	response.Body.Close()
	if response.StatusCode != http.StatusNotFound {
		t.Fatalf("deleted chat = %d", response.StatusCode)
	}
}

func TestChatCreateAndUpdateReposNormalizeBaseBranch(t *testing.T) {
	c, _ := newTestApp(t)
	// Whitespace-only base_branch on create should be defaulted, not stored as whitespace.
	data := c.mustStatus(http.MethodPost, "/chats", map[string]any{
		"message": "hello", "model": "test-model",
		"repos": []string{"o/r"}, "base_branch": "   ",
	}, http.StatusOK)
	_ = data
	var page struct {
		Items []struct {
			ID string `json:"id"`
		} `json:"items"`
	}
	c.decode(http.MethodGet, "/chats", http.StatusOK, &page)
	if len(page.Items) != 1 {
		t.Fatalf("chats = %+v", page)
	}
	chatID := page.Items[0].ID
	var chat struct {
		BaseBranch *string  `json:"base_branch"`
		Repos      []string `json:"repos"`
	}
	c.decode(http.MethodGet, "/chats/"+chatID, http.StatusOK, &chat)
	if chat.BaseBranch == nil || *chat.BaseBranch != "main" {
		t.Fatalf("base_branch = %v, want main", chat.BaseBranch)
	}
	if len(chat.Repos) != 1 || chat.Repos[0] != "o/r" {
		t.Fatalf("repos = %+v", chat.Repos)
	}

	// Whitespace-only base_branch on update should also be defaulted.
	c.mustStatus(http.MethodPatch, "/chats/"+chatID+"/repos", map[string]any{
		"repos": []string{"o/r"}, "base_branch": " \t ",
	}, http.StatusOK)
	c.decode(http.MethodGet, "/chats/"+chatID, http.StatusOK, &chat)
	if chat.BaseBranch == nil || *chat.BaseBranch != "main" {
		t.Fatalf("updated base_branch = %v, want main", chat.BaseBranch)
	}

	// A valid explicit base branch is preserved (trimmed).
	c.mustStatus(http.MethodPatch, "/chats/"+chatID+"/repos", map[string]any{
		"repos": []string{"o/r"}, "base_branch": "  develop  ",
	}, http.StatusOK)
	c.decode(http.MethodGet, "/chats/"+chatID, http.StatusOK, &chat)
	if chat.BaseBranch == nil || *chat.BaseBranch != "develop" {
		t.Fatalf("trimmed base_branch = %v, want develop", chat.BaseBranch)
	}
}

func TestChatFailureIsStreamedAndSaved(t *testing.T) {
	c, _ := newTestApp(t)
	data := c.mustStatus(http.MethodPost, "/chats", map[string]any{
		"message": "[fail]", "model": "test-model",
	}, http.StatusOK)
	if !strings.Contains(string(data), "Stub LLM failure") {
		t.Fatalf("stream = %s", data)
	}
	var page struct {
		Items []struct {
			ID string `json:"id"`
		} `json:"items"`
	}
	c.decode(http.MethodGet, "/chats", http.StatusOK, &page)
	var chat struct {
		Messages []struct {
			Status  string `json:"status"`
			Content string `json:"content"`
		} `json:"messages"`
	}
	c.decode(http.MethodGet, "/chats/"+page.Items[0].ID, http.StatusOK, &chat)
	if len(chat.Messages) != 2 || chat.Messages[1].Status != "failed" {
		t.Fatalf("messages = %+v", chat.Messages)
	}
	if !strings.Contains(chat.Messages[1].Content, "Stub LLM failure") {
		t.Fatalf("reply = %q", chat.Messages[1].Content)
	}
}

func addSkillFolder(t *testing.T, c *client) string {
	t.Helper()
	folder := t.TempDir()
	dir := filepath.Join(folder, "review")
	if err := os.MkdirAll(dir, 0o700); err != nil {
		t.Fatal(err)
	}
	skill := "---\nname: review-code\ndescription: Use it for review-code\n---\n# Review\n\nLook closely."
	if err := os.WriteFile(filepath.Join(dir, "SKILL.md"), []byte(skill), 0o600); err != nil {
		t.Fatal(err)
	}
	var result struct {
		Folder struct {
			Path       string `json:"path"`
			SkillCount int    `json:"skill_count"`
		} `json:"folder"`
		Problems []string `json:"problems"`
	}
	data := c.mustStatus(http.MethodPost, "/skill-folders", map[string]any{"path": folder}, http.StatusOK)
	if err := json.Unmarshal(data, &result); err != nil {
		t.Fatal(err)
	}
	if result.Folder.Path != folder || result.Folder.SkillCount != 1 || len(result.Problems) != 0 {
		t.Fatalf("added folder = %+v", result)
	}
	return folder
}

func TestSkillFolders(t *testing.T) {
	c, _ := newTestApp(t)
	// An empty list, not null, so the page shows the form
	if data := c.mustStatus(http.MethodGet, "/skill-folders", nil, http.StatusOK); strings.TrimSpace(string(data)) != "[]" {
		t.Fatalf("no folders = %s", data)
	}
	folder := addSkillFolder(t, c)
	var list []map[string]any
	c.decode(http.MethodGet, "/skills", http.StatusOK, &list)
	if len(list) != 1 || list[0]["name"] != "review-code" || list[0]["folder"] != folder {
		t.Fatalf("skills = %+v", list)
	}
	// The page shows when each skill was last seen, and what the scan left out
	if seen, _ := list[0]["last_seen_at"].(string); seen == "" {
		t.Fatalf("skill with no last_seen_at = %+v", list[0])
	}
	var folders []struct {
		Problems []string `json:"problems"`
	}
	c.decode(http.MethodGet, "/skill-folders", http.StatusOK, &folders)
	if len(folders) != 1 || folders[0].Problems == nil || len(folders[0].Problems) != 0 {
		t.Fatalf("folders = %+v", folders)
	}
	c.mustStatus(http.MethodPost, "/skill-folders", map[string]any{"path": "relative"}, http.StatusUnprocessableEntity)
	c.mustStatus(http.MethodPost, "/skill-folders/rescan", nil, http.StatusOK)
	c.mustStatus(http.MethodDelete, "/skill-folders?path="+url.QueryEscape(folder), nil, http.StatusNoContent)
	c.mustStatus(http.MethodDelete, "/skill-folders?path="+url.QueryEscape(folder), nil, http.StatusNotFound)
	c.decode(http.MethodGet, "/skills", http.StatusOK, &list)
	if len(list) != 0 {
		t.Fatalf("skills after removing the folder = %+v", list)
	}
}

// The agent searches the skills and loads one itself, instead of being handed every
// description.
func TestChatFindsAndLoadsASkill(t *testing.T) {
	c, _ := newTestApp(t)
	addSkillFolder(t, c)
	data := c.mustStatus(http.MethodPost, "/chats", map[string]any{
		"message": "Review this [skill]", "model": "test-model",
	}, http.StatusOK)
	stream := string(data)
	for _, want := range []string{
		`"step":"find_skills review"`, `"step":"load_skills review-code"`,
		"Stub reply: Skill: review-code", "Look closely.",
	} {
		if !strings.Contains(stream, want) {
			t.Fatalf("stream is missing %q:\n%s", want, stream)
		}
	}
}

func TestApiIntegrationsKeepTheirSecret(t *testing.T) {
	c, configuration := newTestApp(t)
	data := c.mustStatus(http.MethodPost, "/api-integrations", map[string]any{
		"name": "GitLab", "description": "Issues", "base_url": "https://gitlab.example.com/api/v4/",
		"secret": " glpat-secret-token ",
	}, http.StatusCreated)
	if strings.Contains(string(data), "glpat-secret-token") {
		t.Fatal("the response contains the secret")
	}
	var created map[string]any
	if err := json.Unmarshal(data, &created); err != nil {
		t.Fatal(err)
	}
	if created["base_url"] != "https://gitlab.example.com/api/v4" {
		t.Fatalf("base_url = %v", created["base_url"])
	}
	c.mustStatus(http.MethodPost, "/api-integrations", map[string]any{
		"name": "GitLab", "description": "Issues", "base_url": "https://gitlab.example.com/api/v4",
		"secret": "another",
	}, http.StatusConflict)
	file, err := os.ReadFile(configuration.DatabasePath)
	if err != nil {
		t.Fatal(err)
	}
	if bytes.Contains(file, []byte("glpat-secret-token")) {
		t.Fatal("the secret is in the database in plaintext")
	}
	c.mustStatus(http.MethodDelete, "/api-integrations/"+created["id"].(string), nil, http.StatusNoContent)
}

func TestAgentSecretsKeepTheirValue(t *testing.T) {
	c, configuration := newTestApp(t)
	data := c.mustStatus(http.MethodPost, "/secrets", map[string]any{
		"name": "OPENAI_API_KEY", "description": "For the evals", "value": " sk-test-value ",
	}, http.StatusCreated)
	if strings.Contains(string(data), "sk-test-value") {
		t.Fatal("the response contains the value")
	}
	var created struct {
		ID          string `json:"id"`
		Name        string `json:"name"`
		Description string `json:"description"`
	}
	if err := json.Unmarshal(data, &created); err != nil {
		t.Fatal(err)
	}
	if created.Name != "OPENAI_API_KEY" || created.Description != "For the evals" {
		t.Fatalf("created = %+v", created)
	}
	list := c.mustStatus(http.MethodGet, "/secrets", nil, http.StatusOK)
	if strings.Contains(string(list), "sk-test-value") {
		t.Fatal("the list contains the value")
	}

	c.mustStatus(http.MethodPost, "/secrets", map[string]any{
		"name": "OPENAI_API_KEY", "description": "Again", "value": "other",
	}, http.StatusConflict)
	c.mustStatus(http.MethodPost, "/secrets", map[string]any{
		"name": "not a name", "description": "Bad", "value": "v",
	}, http.StatusUnprocessableEntity)
	c.mustStatus(http.MethodPost, "/secrets", map[string]any{
		"name": "NO_DESCRIPTION", "description": " ", "value": "v",
	}, http.StatusUnprocessableEntity)
	c.mustStatus(http.MethodPost, "/secrets", map[string]any{
		"name": "NO_VALUE", "description": "Empty", "value": " ",
	}, http.StatusUnprocessableEntity)

	// A saved value stays when the update doesn't have one
	c.mustStatus(http.MethodPut, "/secrets/"+created.ID, map[string]any{
		"name": "OPENAI_KEY", "description": "Renamed",
	}, http.StatusOK)
	stored, err := agent_secret.NewAgentSecretStore(configuration.DatabasePath, mustCipher(t, configuration.DatabasePath))
	if err != nil {
		t.Fatal(err)
	}
	values, err := stored.ListWithValues()
	if err != nil || len(values) != 1 {
		t.Fatalf("values = %+v, %v", values, err)
	}
	if values[0].Name != "OPENAI_KEY" || values[0].Value != "sk-test-value" {
		t.Fatalf("stored = %+v", values[0])
	}
	file, err := os.ReadFile(configuration.DatabasePath)
	if err != nil {
		t.Fatal(err)
	}
	if bytes.Contains(file, []byte("sk-test-value")) {
		t.Fatal("the value is in the database in plaintext")
	}

	c.mustStatus(http.MethodPut, "/secrets/missing", map[string]any{
		"name": "MISSING", "description": "Missing",
	}, http.StatusNotFound)
	c.mustStatus(http.MethodDelete, "/secrets/"+created.ID, nil, http.StatusNoContent)
	c.mustStatus(http.MethodDelete, "/secrets/"+created.ID, nil, http.StatusNotFound)
}

// mustCipher is the app's cipher for the database, which the API also uses.
func mustCipher(t *testing.T, path string) *security.SecretCipher {
	t.Helper()
	cipher, err := settings.OpenCipher(path)
	if err != nil {
		t.Fatal(err)
	}
	return cipher
}

func TestWorkerRunsLimit(t *testing.T) {
	c, _ := newTestApp(t)
	var config struct {
		Worker struct {
			MaxConcurrentRuns int `json:"max_concurrent_runs"`
		} `json:"worker"`
	}
	c.decode(http.MethodGet, "/config", http.StatusOK, &config)
	if config.Worker.MaxConcurrentRuns != 1 {
		t.Fatalf("max_concurrent_runs = %d, want 1 before it's set", config.Worker.MaxConcurrentRuns)
	}

	c.mustStatus(http.MethodPut, "/config/worker", map[string]any{"max_concurrent_runs": 3}, http.StatusNoContent)
	c.decode(http.MethodGet, "/config", http.StatusOK, &config)
	if config.Worker.MaxConcurrentRuns != 3 {
		t.Fatalf("max_concurrent_runs = %d, want 3", config.Worker.MaxConcurrentRuns)
	}

	// A limit outside 1-5 is refused, and the saved one stays
	c.mustStatus(http.MethodPut, "/config/worker", map[string]any{"max_concurrent_runs": 0}, http.StatusUnprocessableEntity)
	c.mustStatus(http.MethodPut, "/config/worker", map[string]any{"max_concurrent_runs": 11}, http.StatusUnprocessableEntity)
	c.mustStatus(http.MethodPut, "/config/worker", map[string]any{"max_concurrent_runs": -1}, http.StatusUnprocessableEntity)
	c.decode(http.MethodGet, "/config", http.StatusOK, &config)
	if config.Worker.MaxConcurrentRuns != 3 {
		t.Fatalf("max_concurrent_runs = %d after a refused change, want 3", config.Worker.MaxConcurrentRuns)
	}
}

func TestUpdaterSettings(t *testing.T) {
	c, _ := newTestApp(t)
	var config struct {
		Updater struct {
			Enabled       bool    `json:"enabled"`
			LastCheckedAt *string `json:"last_checked_at"`
		} `json:"updater"`
	}
	c.decode(http.MethodGet, "/config", http.StatusOK, &config)
	if !config.Updater.Enabled || config.Updater.LastCheckedAt != nil {
		t.Fatalf("updater defaults = %+v, want enabled and never checked", config.Updater)
	}

	var claim struct {
		Check bool `json:"check"`
	}
	c.decode(http.MethodPost, "/config/updater/check", http.StatusOK, &claim)
	if !claim.Check {
		t.Fatal("the first updater check wasn't claimed")
	}
	c.decode(http.MethodPost, "/config/updater/check", http.StatusOK, &claim)
	if claim.Check {
		t.Fatal("a second check on the same day was claimed")
	}
	c.decode(http.MethodGet, "/config", http.StatusOK, &config)
	if config.Updater.LastCheckedAt == nil {
		t.Fatal("the daily check's timestamp wasn't saved")
	}

	c.mustStatus(http.MethodPut, "/config/updater", map[string]any{
		"enabled": false, "last_checked_at": config.Updater.LastCheckedAt,
	}, http.StatusNoContent)
	c.decode(http.MethodGet, "/config", http.StatusOK, &config)
	if config.Updater.Enabled || config.Updater.LastCheckedAt != nil {
		t.Fatalf("updater after it was disabled = %+v, want disabled with a fresh check", config.Updater)
	}
	c.decode(http.MethodPost, "/config/updater/check", http.StatusOK, &claim)
	if claim.Check {
		t.Fatal("a disabled updater claimed a check")
	}
}

func TestTaskRunsAndLogs(t *testing.T) {
	c, configuration := newTestApp(t)
	taskStore, err := tasks.NewTaskStore(configuration.DatabasePath)
	if err != nil {
		t.Fatal(err)
	}
	runStore, err := tasks.NewRunStore(configuration.DatabasePath)
	if err != nil {
		t.Fatal(err)
	}
	service := tasks.NewTaskService(taskStore, runStore)

	data := c.mustStatus(http.MethodPost, "/tasks", map[string]any{
		"instruction": "Say hello", "model": "test-model",
	}, http.StatusAccepted)
	var created struct {
		ID string `json:"id"`
	}
	if err := json.Unmarshal(data, &created); err != nil {
		t.Fatal(err)
	}
	run, err := service.StartNextRun()
	if err != nil {
		t.Fatal(err)
	}
	if run == nil {
		t.Fatal("no run started")
	}
	w := worker.NewWorker(service, configuration)
	w.DoRun(run)

	var tasksPage struct {
		Items []struct {
			Status string `json:"status"`
		} `json:"items"`
	}
	c.decode(http.MethodGet, "/tasks", http.StatusOK, &tasksPage)
	if len(tasksPage.Items) != 1 || tasksPage.Items[0].Status != "success" {
		t.Fatalf("tasks = %+v", tasksPage)
	}
	var runs struct {
		Items []struct {
			Result string `json:"result"`
			Status string `json:"status"`
		} `json:"items"`
	}
	c.decode(http.MethodGet, "/tasks/"+created.ID+"/runs", http.StatusOK, &runs)
	if len(runs.Items) != 1 || runs.Items[0].Status != "success" || runs.Items[0].Result == "" {
		t.Fatalf("runs = %+v", runs)
	}
	var logs struct {
		Items []map[string]any `json:"items"`
		Total int              `json:"total"`
		Run   struct {
			ID         string `json:"id"`
			Status     string `json:"status"`
			StartedAt  string `json:"started_at"`
			FinishedAt string `json:"finished_at"`
		} `json:"run"`
	}
	c.decode(http.MethodGet, "/runs/"+run.ID+"/logs", http.StatusOK, &logs)
	// The logs page shows which run they belong to, so it needs the run too
	if logs.Run.ID != run.ID || logs.Run.Status != "success" || logs.Run.StartedAt == "" {
		t.Fatalf("run = %+v, want run %q", logs.Run, run.ID)
	}
	types := map[string]bool{}
	for _, log := range logs.Items {
		types[fmt.Sprint(log["type"])] = true
	}
	for _, want := range []string{"system", "human", "ai"} {
		if !types[want] {
			t.Fatalf("logs are missing %q: %+v", want, logs.Items)
		}
	}
	if logs.Total != len(logs.Items) {
		t.Fatalf("total = %d, want %d", logs.Total, len(logs.Items))
	}
	// The activity tab polls only the newest log
	var latest map[string]any
	c.decode(http.MethodGet, "/runs/"+run.ID+"/logs/latest", http.StatusOK, &latest)
	if fmt.Sprint(latest["seq"]) != fmt.Sprint(logs.Items[len(logs.Items)-1]["seq"]) {
		t.Fatalf("latest log = %+v, want the last of %+v", latest, logs.Items)
	}
	c.mustStatus(http.MethodGet, "/runs/missing/logs/latest", nil, http.StatusNotFound)

	// A page of the logs, which the logs page pages through. The default order is oldest first.
	if logs.Total < 2 {
		t.Fatalf("logs = %+v, want at least 2 to page", logs.Items)
	}
	var firstPage struct {
		Items []map[string]any `json:"items"`
		Total int              `json:"total"`
	}
	c.decode(http.MethodGet, "/runs/"+run.ID+"/logs?limit=1&offset=0", http.StatusOK, &firstPage)
	if len(firstPage.Items) != 1 || firstPage.Total != logs.Total {
		t.Fatalf("first page = %+v, want 1 of %d", firstPage, logs.Total)
	}
	if fmt.Sprint(firstPage.Items[0]["seq"]) != fmt.Sprint(logs.Items[0]["seq"]) {
		t.Fatalf("first page = %+v, want the oldest log first", firstPage.Items)
	}
	var secondPage struct {
		Items []map[string]any `json:"items"`
	}
	c.decode(http.MethodGet, "/runs/"+run.ID+"/logs?limit=1&offset=1", http.StatusOK, &secondPage)
	if len(secondPage.Items) != 1 ||
		fmt.Sprint(secondPage.Items[0]["seq"]) != fmt.Sprint(logs.Items[1]["seq"]) {
		t.Fatalf("second page = %+v, want %+v", secondPage.Items, logs.Items[1])
	}
	// Newest first, which the logs page can sort by
	var newestFirst struct {
		Items []map[string]any `json:"items"`
	}
	c.decode(http.MethodGet, "/runs/"+run.ID+"/logs?order=desc", http.StatusOK, &newestFirst)
	if len(newestFirst.Items) == 0 ||
		fmt.Sprint(newestFirst.Items[0]["seq"]) != fmt.Sprint(logs.Items[len(logs.Items)-1]["seq"]) {
		t.Fatalf("order=desc = %+v, want the newest log first", newestFirst.Items)
	}
	c.mustStatus(http.MethodGet, "/runs/"+run.ID+"/logs?order=sideways", nil, http.StatusUnprocessableEntity)
	c.mustStatus(http.MethodGet, "/runs/"+run.ID+"/logs?limit=0", nil, http.StatusUnprocessableEntity)
	c.mustStatus(http.MethodGet, "/runs/missing/logs", nil, http.StatusNotFound)

	// The run's own page reads the run, and needs the task it belongs to, which the run's
	// id alone doesn't say
	var detail struct {
		ID        string  `json:"id"`
		Status    string  `json:"status"`
		Result    *string `json:"result"`
		Model     *string `json:"model"`
		StartedAt string  `json:"started_at"`
		Task      struct {
			ID          string  `json:"id"`
			Title       *string `json:"title"`
			Instruction string  `json:"instruction"`
		} `json:"task"`
	}
	c.decode(http.MethodGet, "/runs/"+run.ID, http.StatusOK, &detail)
	if detail.ID != run.ID || detail.Status != "success" || detail.Result == nil || *detail.Result == "" {
		t.Fatalf("run = %+v, want %q with its result", detail, run.ID)
	}
	if detail.Model == nil || *detail.Model != "test-model" || detail.StartedAt == "" {
		t.Fatalf("run = %+v, want its model and start", detail)
	}
	if detail.Task.ID != created.ID || detail.Task.Instruction != "Say hello" {
		t.Fatalf("run task = %+v, want task %q", detail.Task, created.ID)
	}
	c.mustStatus(http.MethodGet, "/runs/missing", nil, http.StatusNotFound)

	c.mustStatus(http.MethodDelete, "/tasks/"+created.ID, nil, http.StatusNoContent)
	c.decode(http.MethodGet, "/tasks", http.StatusOK, &tasksPage)
	if len(tasksPage.Items) != 0 {
		t.Fatalf("task wasn't deleted: %+v", tasksPage.Items)
	}
}

func toolCall(id, name, arguments string) map[string]any {
	return map[string]any{"role": "assistant", "content": nil, "tool_calls": []map[string]any{{
		"id": id, "type": "function",
		"function": map[string]any{"name": name, "arguments": arguments},
	}}}
}

// fakeLLM is an OpenAI-compatible server: a plain reply, a calculator tool call for
// [calc], find_skills then load_skills for [skill], and titles.
func fakeLLM(w http.ResponseWriter, request *http.Request) {
	if request.Method == http.MethodGet && request.URL.Path == "/v1/models" {
		w.Header().Set("Content-Type", "application/json")
		_, _ = io.WriteString(w, `{"object":"list","data":[{"id":"test-model","object":"model","max_model_len":32768}]}`)
		return
	}
	if request.Method != http.MethodPost || request.URL.Path != "/v1/chat/completions" {
		http.NotFound(w, request)
		return
	}
	var body struct {
		Model    string `json:"model"`
		Stream   bool   `json:"stream"`
		Messages []struct {
			Role       string `json:"role"`
			ToolCallID string `json:"tool_call_id"`
			Content    any    `json:"content"`
		} `json:"messages"`
		Tools []struct {
			Function struct {
				Name string `json:"name"`
			} `json:"function"`
		} `json:"tools"`
	}
	_ = json.NewDecoder(request.Body).Decode(&body)
	text := func(value any) string { return fmt.Sprint(value) }
	lastUser := -1
	for i, message := range body.Messages {
		if message.Role == "user" {
			lastUser = i
		}
	}
	prompt := ""
	if lastUser >= 0 {
		prompt = text(body.Messages[lastUser].Content)
	}
	// [slow] replies once the request is cancelled, or after 10 seconds
	if strings.Contains(prompt, "[slow]") {
		select {
		case <-request.Context().Done():
			return
		case <-time.After(10 * time.Second):
		}
	}
	hasTool := lastUser >= 0 && lastUser+1 < len(body.Messages)
	// [skill] searches, then loads what it found, then reports it
	toolNames := make(map[string]bool, len(body.Tools))
	for _, tool := range body.Tools {
		toolNames[tool.Function.Name] = true
	}
	found, loaded := "", ""
	for _, message := range body.Messages[min(lastUser+1, len(body.Messages)):] {
		if message.Role != "tool" {
			continue
		}
		switch message.ToolCallID {
		case "call_find":
			found = text(message.Content)
		case "call_load":
			loaded = text(message.Content)
		}
	}

	message := map[string]any{"role": "assistant", "content": "Stub reply: ok"}
	finish := "stop"
	if strings.Contains(prompt, "[fail]") {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusBadRequest)
		_, _ = io.WriteString(w, `{"error":{"message":"Stub LLM failure"}}`)
		return
	}
	if text(body.Messages[0].Content) == "" {
		_ = text(body.Messages[0].Content)
	}
	if strings.HasPrefix(text(body.Messages[0].Content), "You write titles for chats.") {
		message["content"] = "A title"
	} else if strings.Contains(prompt, "[skill]") && !toolNames["find_skills"] {
		message["content"] = "Stub reply: no skills"
	} else if strings.Contains(prompt, "[skill]") && loaded != "" {
		message["content"] = "Stub reply: " + loaded
	} else if strings.Contains(prompt, "[skill]") && found != "" {
		message = toolCall("call_load", "load_skills", `{"skill_name":"review-code"}`)
		finish = "tool_calls"
	} else if strings.Contains(prompt, "[skill]") {
		message = toolCall("call_find", "find_skills", `{"search":"review"}`)
		finish = "tool_calls"
	} else if strings.Contains(prompt, "[calc]") && !hasTool {
		message = toolCall("call_1", "calculator", `{"expression":"6*7"}`)
		finish = "tool_calls"
	} else if hasTool && strings.Contains(prompt, "[calc]") {
		message["content"] = "Stub reply: calculator returned 42"
	}

	base := map[string]any{"id": "chatcmpl-test", "created": 1, "model": body.Model}
	if !body.Stream {
		base["object"] = "chat.completion"
		base["choices"] = []map[string]any{{"index": 0, "message": message, "finish_reason": finish}}
		base["usage"] = map[string]int{"prompt_tokens": 10, "completion_tokens": 5}
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(base)
		return
	}
	w.Header().Set("Content-Type", "text/event-stream")
	for _, choice := range []map[string]any{
		{"index": 0, "delta": message, "finish_reason": nil},
		{"index": 0, "delta": map[string]any{}, "finish_reason": finish},
	} {
		chunk := map[string]any{}
		for key, value := range base {
			chunk[key] = value
		}
		chunk["object"] = "chat.completion.chunk"
		chunk["choices"] = []map[string]any{choice}
		data, _ := json.Marshal(chunk)
		fmt.Fprintf(w, "data: %s\n\n", data)
	}
	_, _ = io.WriteString(w, "data: [DONE]\n\n")
}

// An empty time zone means the default, UTC, rather than being stored as it is.
func TestTaskTimezonesAreNormalized(t *testing.T) {
	c, _ := newTestApp(t)
	created := func(body map[string]any) string {
		t.Helper()
		var task struct {
			ID string `json:"id"`
		}
		if err := json.Unmarshal(c.mustStatus(http.MethodPost, "/tasks", body, http.StatusAccepted), &task); err != nil {
			t.Fatal(err)
		}
		return task.ID
	}
	timezoneOf := func(taskID string) string {
		t.Helper()
		var task struct {
			Timezone string `json:"timezone"`
		}
		c.decode(http.MethodGet, "/tasks/"+taskID, http.StatusOK, &task)
		return task.Timezone
	}
	scheduled := func(timezone any) map[string]any {
		body := map[string]any{"instruction": "Daily report", "model": "test-model", "schedule": "0 9 * * *"}
		if timezone != nil {
			body["timezone"] = timezone
		}
		return body
	}

	// A missing time zone and an empty one both store UTC
	missing := created(scheduled(nil))
	if got := timezoneOf(missing); got != "UTC" {
		t.Fatalf("timezone without one = %q, want UTC", got)
	}
	empty := created(scheduled(""))
	if got := timezoneOf(empty); got != "UTC" {
		t.Fatalf("timezone for an empty one = %q, want UTC", got)
	}

	// An update normalizes it the same way, and a known time zone is kept
	c.mustStatus(http.MethodPatch, "/tasks/"+missing, scheduled(""), http.StatusOK)
	if got := timezoneOf(missing); got != "UTC" {
		t.Fatalf("timezone after an empty update = %q, want UTC", got)
	}
	jakarta := created(scheduled("Asia/Jakarta"))
	c.mustStatus(http.MethodPatch, "/tasks/"+jakarta, scheduled("Asia/Jakarta"), http.StatusOK)
	if got := timezoneOf(jakarta); got != "Asia/Jakarta" {
		t.Fatalf("timezone after an update = %q, want Asia/Jakarta", got)
	}

	// Whitespace and unknown zones are still rejected
	for _, timezone := range []string{"   ", "Mars/Olympus"} {
		c.mustStatus(http.MethodPost, "/tasks", scheduled(timezone), http.StatusUnprocessableEntity)
		c.mustStatus(http.MethodPatch, "/tasks/"+empty, scheduled(timezone), http.StatusUnprocessableEntity)
	}
	if got := timezoneOf(empty); got != "UTC" {
		t.Fatalf("timezone after a rejected update = %q, want UTC", got)
	}
}

func TestTasksOnlyTakeTheSchedulesTheFormOffers(t *testing.T) {
	c, configuration := newTestApp(t)
	for _, schedule := range []string{"0 9 15 * *", "0 9 * * 1/2"} {
		c.mustStatus(http.MethodPost, "/tasks", map[string]any{
			"instruction": "Report", "model": "test-model", "schedule": schedule,
		}, http.StatusUnprocessableEntity)
	}

	// A task saved before then keeps its schedule when it's edited
	store, err := tasks.NewTaskStore(configuration.DatabasePath)
	if err != nil {
		t.Fatal(err)
	}
	old, model, timezone := "0 9 * * 1/2", "test-model", "UTC"
	taskID, err := store.CreateTask(tasks.TaskDTO{
		Instruction: "Old report", Model: &model, TimeoutMinutes: 15, Schedule: &old, Timezone: &timezone,
	})
	if err != nil {
		t.Fatal(err)
	}
	c.mustStatus(http.MethodPatch, "/tasks/"+taskID, map[string]any{
		"instruction": "Renamed report", "model": "test-model", "schedule": old, "timezone": "UTC",
	}, http.StatusOK)
	c.mustStatus(http.MethodPatch, "/tasks/"+taskID, map[string]any{
		"instruction": "Renamed report", "model": "test-model", "schedule": "0 9 15 * *", "timezone": "UTC",
	}, http.StatusUnprocessableEntity)
}

func TestDeletingChatsDeletesTheirSandboxes(t *testing.T) {
	// limactl isn't found, so this never touches a real VM
	t.Setenv("PATH", "")
	t.Setenv("CAPRI_DATA_DIR", t.TempDir())
	c, _ := newTestApp(t)
	newChat := func() string {
		c.mustStatus(http.MethodPost, "/chats", map[string]any{"message": "hello", "model": "test-model"}, http.StatusOK)
		var page struct {
			Items []map[string]any `json:"items"`
		}
		c.decode(http.MethodGet, "/chats", http.StatusOK, &page)
		chatID := page.Items[0]["id"].(string)
		folder := filepath.Join(sandbox.WorkspaceRoot(), chatID)
		if err := os.MkdirAll(folder, 0o700); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(folder, "notes.txt"), []byte("work"), 0o600); err != nil {
			t.Fatal(err)
		}
		return chatID
	}

	one, two := newChat(), newChat()
	c.mustStatus(http.MethodDelete, "/chats/"+one, nil, http.StatusNoContent)
	c.mustStatus(http.MethodPost, "/chats/bulk-delete", map[string]any{"ids": []string{two}}, http.StatusOK)
	for _, chatID := range []string{one, two} {
		if _, err := os.Stat(filepath.Join(sandbox.WorkspaceRoot(), chatID)); !os.IsNotExist(err) {
			t.Errorf("chat %s's sandbox folder is still there: %v", chatID, err)
		}
	}
}

func TestDeletingAChatStopsItsReply(t *testing.T) {
	t.Setenv("PATH", "")
	t.Setenv("CAPRI_DATA_DIR", t.TempDir())
	c, _ := newTestApp(t)

	streamed := make(chan string, 1)
	go func() {
		response := c.request(http.MethodPost, "/chats", map[string]any{"message": "[slow]", "model": "test-model"})
		defer response.Body.Close()
		data, _ := io.ReadAll(response.Body)
		streamed <- string(data)
	}()
	var chatID string
	for deadline := time.Now().Add(5 * time.Second); chatID == "" && time.Now().Before(deadline); {
		var page struct {
			Items []map[string]any `json:"items"`
		}
		c.decode(http.MethodGet, "/chats", http.StatusOK, &page)
		if len(page.Items) == 1 {
			chatID = page.Items[0]["id"].(string)
		} else {
			time.Sleep(20 * time.Millisecond)
		}
	}
	if chatID == "" {
		t.Fatal("the chat wasn't created")
	}
	folder := filepath.Join(sandbox.WorkspaceRoot(), chatID)
	if err := os.MkdirAll(folder, 0o700); err != nil {
		t.Fatal(err)
	}

	c.mustStatus(http.MethodDelete, "/chats/"+chatID, nil, http.StatusNoContent)
	// Deleting it again before the reply has ended
	c.mustStatus(http.MethodPost, "/chats/bulk-delete", map[string]any{"ids": []string{chatID}}, http.StatusOK)
	select {
	case stream := <-streamed:
		if strings.Contains(stream, "Stub reply") {
			t.Fatalf("the reply finished instead of stopping:\n%s", stream)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("the reply didn't stop")
	}
	c.mustStatus(http.MethodGet, "/chats/"+chatID, nil, http.StatusNotFound)
	// The reply deletes the sandbox as it ends, just after the stream closes
	for deadline := time.Now().Add(2 * time.Second); time.Now().Before(deadline); time.Sleep(20 * time.Millisecond) {
		if _, err := os.Stat(folder); os.IsNotExist(err) {
			return
		}
	}
	t.Fatal("the chat's sandbox folder is still there")
}
func TestPinChatsAndTasks(t *testing.T) {
	c, _ := newTestApp(t)
	c.mustStatus(http.MethodPost, "/chats", map[string]any{
		"message": "Keep this chat", "model": "test-model",
	}, http.StatusOK)
	c.mustStatus(http.MethodPost, "/tasks", map[string]any{
		"title": "Keep this task", "instruction": "Do it", "model": "test-model",
	}, http.StatusAccepted)
	var page struct {
		Items []struct {
			ID     string `json:"id"`
			Pinned bool   `json:"pinned"`
		} `json:"items"`
	}
	c.decode(http.MethodGet, "/chats", http.StatusOK, &page)
	chatID := page.Items[0].ID
	c.decode(http.MethodGet, "/tasks", http.StatusOK, &page)
	taskID := page.Items[0].ID
	if page.Items[0].Pinned {
		t.Fatal("a new task is pinned")
	}

	for _, path := range []string{"/chats/" + chatID + "/pin", "/tasks/" + taskID + "/pin"} {
		var pinned struct {
			ID       string  `json:"id"`
			Pinned   bool    `json:"pinned"`
			PinnedAt *string `json:"pinned_at"`
		}
		c.decode(http.MethodPost, path, http.StatusOK, &pinned)
		if !pinned.Pinned || pinned.PinnedAt == nil {
			t.Fatalf("pin %s = %+v", path, pinned)
		}
	}
	for _, kind := range []string{"chats", "tasks"} {
		var filtered struct {
			Items []struct {
				ID     string `json:"id"`
				Pinned bool   `json:"pinned"`
			} `json:"items"`
			Total int `json:"total"`
		}
		c.decode(http.MethodGet, "/"+kind+"?pinned=true&limit=100", http.StatusOK, &filtered)
		if filtered.Total != 1 || len(filtered.Items) != 1 || !filtered.Items[0].Pinned {
			t.Fatalf("pinned %s = %+v", kind, filtered)
		}
		if kind == "chats" && filtered.Items[0].ID != chatID {
			t.Fatalf("pinned chat = %+v", filtered)
		}
		if kind == "tasks" && filtered.Items[0].ID != taskID {
			t.Fatalf("pinned task = %+v", filtered)
		}
		c.mustStatus(http.MethodGet, "/"+kind+"?pinned=invalid", nil, http.StatusUnprocessableEntity)
	}

	c.mustStatus(http.MethodPatch, "/chats/"+chatID+"/title", map[string]any{"title": "Renamed pinned chat"}, http.StatusOK)
	c.mustStatus(http.MethodPatch, "/tasks/"+taskID, map[string]any{
		"title": "Renamed pinned task", "instruction": "Do something else", "model": "test-model",
	}, http.StatusOK)
	for _, kind := range []string{"chats", "tasks"} {
		var filtered struct {
			Items []struct {
				Pinned bool `json:"pinned"`
			} `json:"items"`
			Total int `json:"total"`
		}
		c.decode(http.MethodGet, "/"+kind+"?pinned=true", http.StatusOK, &filtered)
		if filtered.Total != 1 || !filtered.Items[0].Pinned {
			t.Fatalf("%s pin did not survive editing: %+v", kind, filtered)
		}
	}

	c.mustStatus(http.MethodPost, "/chats/"+chatID+"/unpin", nil, http.StatusOK)
	c.mustStatus(http.MethodPost, "/tasks/"+taskID+"/unpin", nil, http.StatusOK)
	for _, kind := range []string{"chats", "tasks"} {
		var filtered struct {
			Total int `json:"total"`
		}
		c.decode(http.MethodGet, "/"+kind+"?pinned=true", http.StatusOK, &filtered)
		if filtered.Total != 0 {
			t.Fatalf("%s after unpin = %+v", kind, filtered)
		}
	}
	c.mustStatus(http.MethodPost, "/chats/missing/pin", nil, http.StatusNotFound)
	c.mustStatus(http.MethodPost, "/tasks/missing/unpin", nil, http.StatusNotFound)

	c.mustStatus(http.MethodPost, "/tasks/"+taskID+"/pin", nil, http.StatusOK)
	c.mustStatus(http.MethodDelete, "/tasks/"+taskID, nil, http.StatusNoContent)
	var filtered struct {
		Total int `json:"total"`
	}
	c.decode(http.MethodGet, "/tasks?pinned=true", http.StatusOK, &filtered)
	if filtered.Total != 0 {
		t.Fatalf("pinned tasks after deleting one = %+v", filtered)
	}
}

type providerList struct {
	Providers []struct {
		Name   string `json:"name"`
		APIURL string `json:"api_url"`
	} `json:"providers"`
}

func TestProviderConfigRejectsWhitespaceOnlyAPIKey(t *testing.T) {
	c, _ := newTestApp(t)

	var before providerList
	c.decode(http.MethodGet, "/config", http.StatusOK, &before)

	response := c.request(http.MethodPost, "/config/providers", map[string]any{
		"name":    "extra",
		"api_url": "https://api.example.com/v1",
		"api_key": "   ",
	})
	defer response.Body.Close()
	body, _ := io.ReadAll(response.Body)
	if response.StatusCode != http.StatusUnprocessableEntity {
		t.Fatalf("status = %d, want 422: %s", response.StatusCode, body)
	}

	var after providerList
	c.decode(http.MethodGet, "/config", http.StatusOK, &after)
	if len(after.Providers) != len(before.Providers) {
		t.Fatalf("providers changed after rejected create: before=%+v after=%+v", before.Providers, after.Providers)
	}
}

func TestProviderConfigAcceptsTrimmedAPIKey(t *testing.T) {
	c, _ := newTestApp(t)

	c.mustStatus(http.MethodPost, "/config/providers", map[string]any{
		"name":    "extra",
		"api_url": "https://api.example.com/v1",
		"api_key": "  sk-test  ",
	}, http.StatusCreated)

	var cfg providerList
	c.decode(http.MethodGet, "/config", http.StatusOK, &cfg)
	found := false
	for _, provider := range cfg.Providers {
		if provider.Name == "extra" {
			found = provider.APIURL == "https://api.example.com/v1"
		}
	}
	if !found {
		t.Fatalf("config = %+v", cfg.Providers)
	}
}

func TestProviderURLChangeNeedsTheKeyAgain(t *testing.T) {
	c, _ := newTestApp(t)

	// The saved key must not follow the URL to another server
	c.mustStatus(http.MethodPut, "/config/providers/test", map[string]any{
		"api_url": "https://api.example.com/v1",
	}, http.StatusUnprocessableEntity)

	c.mustStatus(http.MethodPut, "/config/providers/test", map[string]any{
		"api_url": "https://api.example.com/v1",
		"api_key": "sk-new",
	}, http.StatusNoContent)
}

func TestProvidersCanBeDeleted(t *testing.T) {
	c, _ := newTestApp(t)

	c.mustStatus(http.MethodDelete, "/config/providers/test", nil, http.StatusNoContent)
	c.mustStatus(http.MethodDelete, "/config/providers/test", nil, http.StatusNotFound)

	var cfg providerList
	c.decode(http.MethodGet, "/config", http.StatusOK, &cfg)
	if len(cfg.Providers) != 0 {
		t.Fatalf("providers after delete = %+v", cfg.Providers)
	}
}
