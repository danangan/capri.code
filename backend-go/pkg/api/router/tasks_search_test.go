package router

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/tasks"
)

func TestListTasksTreatsWhitespaceOnlySearchAsNoFilter(t *testing.T) {
	r := newTasksRouter(t)
	rec := postTask(t, r, map[string]any{
		"instruction": "Do it", "model": "gpt-5", "title": "Alpha",
	})
	if rec.Code != http.StatusAccepted {
		t.Fatalf("create status = %d, body = %s", rec.Code, rec.Body.String())
	}

	list := httptest.NewRecorder()
	r.ServeHTTP(list, httptest.NewRequest(http.MethodGet, "/tasks?search=%20%20%20", nil))
	if list.Code != http.StatusOK {
		t.Fatalf("list status = %d, body = %s", list.Code, list.Body.String())
	}
	var page struct {
		Total int             `json:"total"`
		Items []tasks.TaskDTO `json:"items"`
	}
	if err := json.Unmarshal(list.Body.Bytes(), &page); err != nil {
		t.Fatal(err)
	}
	if page.Total != 1 || len(page.Items) != 1 {
		t.Fatalf("page = %+v, want 1 unfiltered task", page)
	}
}
