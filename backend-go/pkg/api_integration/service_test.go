package api_integration

import (
	"bytes"
	"errors"
	"path/filepath"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/security"
)

func newTestService(t *testing.T) *ApiIntegrationService {
	t.Helper()
	path := filepath.Join(t.TempDir(), "integrations.db")
	cipher := security.NewSecretCipher(bytes.Repeat([]byte("k"), security.KeyBytes), []byte("salt"))
	store, err := NewApiIntegrationStore(path, cipher)
	if err != nil {
		t.Fatal(err)
	}
	return NewApiIntegrationService(store)
}

func TestServiceDeleteMissingReturnsNotFound(t *testing.T) {
	service := newTestService(t)
	err := service.Delete("missing")
	var notFound *ApiIntegrationNotFoundError
	if !errors.As(err, &notFound) {
		t.Fatalf("delete missing = %v", err)
	}
}
