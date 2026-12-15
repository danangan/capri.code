package router

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"testing"
	"time"

	"github.com/danangan/capri/backend-go/pkg/usage"
	"github.com/gin-gonic/gin"
)

func usageRouter(t *testing.T, now time.Time) *gin.Engine {
	t.Helper()
	store, err := usage.NewStore(filepath.Join(t.TempDir(), "usage.db"))
	if err != nil {
		t.Fatal(err)
	}
	service := usage.NewUsageService(store)
	service.Now = func() time.Time { return now }
	return serve(func(r gin.IRoutes) { AddUsageRoutes(r, service) })
}

func getJSON(t *testing.T, router *gin.Engine, path string) *httptest.ResponseRecorder {
	t.Helper()
	recorder := httptest.NewRecorder()
	router.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, path, nil))
	return recorder
}

func TestUsageDefaultsToSevenDays(t *testing.T) {
	now := time.Date(2026, 12, 10, 9, 0, 0, 0, time.UTC)
	recorder := getJSON(t, usageRouter(t, now), "/usage")
	if recorder.Code != http.StatusOK {
		t.Fatalf("status = %d, body = %s", recorder.Code, recorder.Body)
	}
	var body usage.Usage
	if err := json.Unmarshal(recorder.Body.Bytes(), &body); err != nil {
		t.Fatal(err)
	}
	if len(body.Days) != usage.Days7 || body.Days[usage.Days7-1].Date != "2026-12-10" {
		t.Errorf("usage = %+v", body)
	}
}

func TestUsageTakesDaysUpToAMonth(t *testing.T) {
	now := time.Date(2026, 12, 10, 9, 0, 0, 0, time.UTC)
	router := usageRouter(t, now)
	recorder := getJSON(t, router, "/usage?days=14")
	if recorder.Code != http.StatusOK {
		t.Fatalf("status = %d", recorder.Code)
	}
	var body usage.Usage
	if err := json.Unmarshal(recorder.Body.Bytes(), &body); err != nil {
		t.Fatal(err)
	}
	if len(body.Days) != usage.Days14 {
		t.Errorf("days = %d", len(body.Days))
	}

	for _, path := range []string{"/usage?days=0", "/usage?days=31", "/usage?days=week"} {
		if code := getJSON(t, router, path).Code; code != http.StatusUnprocessableEntity {
			t.Errorf("%s: status = %d", path, code)
		}
	}
}
