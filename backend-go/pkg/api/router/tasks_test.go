package router

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/tasks"
	"github.com/gin-gonic/gin"
)

func newTasksRouter(t *testing.T) *gin.Engine {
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
	return serve(func(r gin.IRoutes) { AddTaskRoutes(r, tasks.NewTaskService(taskStore, runStore)) })
}

func postTask(t *testing.T, r *gin.Engine, body map[string]any) *httptest.ResponseRecorder {
	t.Helper()
	data, err := json.Marshal(body)
	if err != nil {
		t.Fatal(err)
	}
	rec := httptest.NewRecorder()
	r.ServeHTTP(rec, httptest.NewRequest(http.MethodPost, "/tasks", bytes.NewReader(data)))
	return rec
}

// The chat's task tools and the API share one validation, so their messages match.
func TestCreateTaskValidatesLikeTheTools(t *testing.T) {
	r := newTasksRouter(t)
	cases := []struct {
		name    string
		body    map[string]any
		message string
	}{
		{"empty instruction", map[string]any{"instruction": "  ", "model": "gpt-5"}, "instruction must not be empty"},
		{"empty model", map[string]any{"instruction": "Do it"}, "model must not be empty"},
		{"long title", map[string]any{"instruction": "Do it", "model": "gpt-5", "title": strings.Repeat("a", 81)}, "title must be between 1 and 80 characters"},
		{"repo without an owner", map[string]any{"instruction": "Do it", "model": "gpt-5", "repos": []string{"repo"}}, "repo must be owner/name"},
		{"timeout too long", map[string]any{"instruction": "Do it", "model": "gpt-5", "timeout_minutes": tasks.MaxTimeoutMinutes + 1}, "timeout_minutes must be between 1 and 720"},
		{"unknown time zone", map[string]any{"instruction": "Do it", "model": "gpt-5", "schedule": "0 9 * * 1", "timezone": "Mars/Olympus"}, "timezone must be a known time zone"},
		{"invalid cron", map[string]any{"instruction": "Do it", "model": "gpt-5", "schedule": "every monday"}, "5-field cron schedule"},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			rec := postTask(t, r, testCase.body)
			if rec.Code != http.StatusUnprocessableEntity {
				t.Fatalf("status = %d, body = %s", rec.Code, rec.Body.String())
			}
			var detail struct{ Detail []struct{ Msg string } }
			if err := json.Unmarshal(rec.Body.Bytes(), &detail); err != nil {
				t.Fatal(err)
			}
			if len(detail.Detail) != 1 || !strings.Contains(detail.Detail[0].Msg, testCase.message) {
				t.Fatalf("detail = %v, want %q", detail.Detail, testCase.message)
			}
		})
	}
}

func TestCreateAndEditTaskThroughTheAPI(t *testing.T) {
	r := newTasksRouter(t)
	rec := postTask(t, r, map[string]any{
		"instruction": "Bump the dependencies", "model": "gpt-5",
		"repos": []string{"owner/repo"}, "title": "Dependencies",
	})
	if rec.Code != http.StatusAccepted {
		t.Fatalf("status = %d, body = %s", rec.Code, rec.Body.String())
	}
	var created struct{ ID string }
	if err := json.Unmarshal(rec.Body.Bytes(), &created); err != nil {
		t.Fatal(err)
	}
	// The API's edit takes the whole form, as the task page sends it
	patchBody := []byte(`{"instruction":"Bump the minor dependencies","model":"gpt-5","repos":["owner/repo"],"title":"Dependencies"}`)
	patch := httptest.NewRequest(http.MethodPatch, "/tasks/"+created.ID, bytes.NewReader(patchBody))
	patchRec := httptest.NewRecorder()
	r.ServeHTTP(patchRec, patch)
	if patchRec.Code != http.StatusOK {
		t.Fatalf("status = %d, body = %s", patchRec.Code, patchRec.Body.String())
	}
	var updated tasks.TaskDTO
	if err := json.Unmarshal(patchRec.Body.Bytes(), &updated); err != nil {
		t.Fatal(err)
	}
	if updated.Instruction != "Bump the minor dependencies" || updated.Model == nil || *updated.Model != "gpt-5" {
		t.Fatalf("updated = %+v", updated)
	}
}
