package router

import (
	"encoding/json"
	"github.com/gin-gonic/gin"
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestStatusReportsNothingRunningWithoutServices(t *testing.T) {
	rec := httptest.NewRecorder()
	serve(func(r gin.IRoutes) { AddStatusRoutes(r, nil, nil) }).ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/status", nil))
	if rec.Code != http.StatusOK {
		t.Fatalf("status = %d, body = %s", rec.Code, rec.Body.String())
	}
	var body statusResponse
	if err := json.Unmarshal(rec.Body.Bytes(), &body); err != nil {
		t.Fatal(err)
	}
	if body.Running {
		t.Fatal("reported running with no services")
	}
}
