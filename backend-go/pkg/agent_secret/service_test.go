package agent_secret

import (
	"bytes"
	"errors"
	"path/filepath"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/security"
)

func newTestService(t *testing.T) *AgentSecretService {
	t.Helper()
	path := filepath.Join(t.TempDir(), "secrets.db")
	cipher := security.NewSecretCipher(bytes.Repeat([]byte("k"), security.KeyBytes), []byte("salt"))
	store, err := NewAgentSecretStore(path, cipher)
	if err != nil {
		t.Fatal(err)
	}
	return NewAgentSecretService(store)
}

func TestServiceUpdateMissingReturnsNotFound(t *testing.T) {
	service := newTestService(t)
	_, err := service.Update("missing", AgentSecretUpdate{Name: "X", Description: "Y"})
	var notFound *AgentSecretNotFoundError
	if !errors.As(err, &notFound) {
		t.Fatalf("update missing = %v", err)
	}
}

func TestServiceDeleteMissingReturnsNotFound(t *testing.T) {
	service := newTestService(t)
	err := service.Delete("missing")
	var notFound *AgentSecretNotFoundError
	if !errors.As(err, &notFound) {
		t.Fatalf("delete missing = %v", err)
	}
}
