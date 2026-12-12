package api_integration

import (
	"bytes"
	"errors"
	"path/filepath"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/db"
	"github.com/danangan/capri/backend-go/pkg/security"
)

func newTestStore(t *testing.T) *ApiIntegrationStore {
	t.Helper()
	path := filepath.Join(t.TempDir(), "integrations.db")
	cipher := security.NewSecretCipher(bytes.Repeat([]byte("k"), security.KeyBytes), []byte("salt"))
	store, err := NewApiIntegrationStore(path, cipher)
	if err != nil {
		t.Fatal(err)
	}
	return store
}

func TestCreateRejectsDuplicateName(t *testing.T) {
	store := newTestStore(t)
	_, err := store.Create(NewApiIntegration{
		Name: "GitHub", Description: "d", AuthMethod: BearerToken, BaseURL: "https://api.github.com", Secret: "s1",
	})
	if err != nil {
		t.Fatal(err)
	}
	_, err = store.Create(NewApiIntegration{
		Name: "GitHub", Description: "d2", AuthMethod: BearerToken, BaseURL: "https://api.github.com", Secret: "s2",
	})
	if err == nil {
		t.Fatal("expected duplicate name error")
	}
	if _, duplicate := err.(*DuplicateNameError); !duplicate {
		t.Fatalf("duplicate error = %v", err)
	}
}

func TestDeleteMissingReturnsNotFound(t *testing.T) {
	store := newTestStore(t)
	err := store.Delete("missing")
	if !errors.Is(err, db.ErrNotFound) {
		t.Fatalf("delete missing = %v", err)
	}
}
