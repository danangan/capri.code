package agent_secret

import (
	"bytes"
	"errors"
	"os"
	"path/filepath"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/db"
	"github.com/danangan/capri/backend-go/pkg/security"
)

func newTestStore(t *testing.T) (*AgentSecretStore, string) {
	t.Helper()
	path := filepath.Join(t.TempDir(), "secrets.db")
	cipher := security.NewSecretCipher(bytes.Repeat([]byte("k"), security.KeyBytes), []byte("salt"))
	store, err := NewAgentSecretStore(path, cipher)
	if err != nil {
		t.Fatal(err)
	}
	return store, path
}

func TestSecretsKeepTheirValuesEncrypted(t *testing.T) {
	store, path := newTestStore(t)
	created, err := store.Create(NewAgentSecret{
		Name: "OPENAI_API_KEY", Description: "For the evals", Value: "sk-test-value",
	})
	if err != nil {
		t.Fatal(err)
	}
	if created.Name != "OPENAI_API_KEY" || created.Description != "For the evals" {
		t.Fatalf("created = %+v", created)
	}

	list, err := store.ListSecrets()
	if err != nil || len(list) != 1 {
		t.Fatalf("list = %+v, %v", list, err)
	}
	withValues, err := store.ListWithValues()
	if err != nil || len(withValues) != 1 || withValues[0].Value != "sk-test-value" {
		t.Fatalf("with values = %+v, %v", withValues, err)
	}

	file, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if bytes.Contains(file, []byte("sk-test-value")) {
		t.Fatal("the value is in the database in plaintext")
	}

	if _, err := store.Create(NewAgentSecret{
		Name: "OPENAI_API_KEY", Description: "Again", Value: "other",
	}); err == nil {
		t.Fatal("a duplicate name was created")
	} else if _, duplicate := err.(*DuplicateNameError); !duplicate {
		t.Fatalf("duplicate error = %v", err)
	}
}

func TestUpdateKeepsTheValueUnlessGiven(t *testing.T) {
	store, _ := newTestStore(t)
	created, err := store.Create(NewAgentSecret{
		Name: "OPENAI_API_KEY", Description: "For the evals", Value: "sk-test-value",
	})
	if err != nil {
		t.Fatal(err)
	}

	updated, err := store.Update(created.ID, AgentSecretUpdate{
		Name: "OPENAI_KEY", Description: "Renamed",
	})
	if err != nil || updated == nil {
		t.Fatalf("update = %+v, %v", updated, err)
	}
	if updated.Name != "OPENAI_KEY" || updated.Description != "Renamed" {
		t.Fatalf("updated = %+v", updated)
	}
	withValues, err := store.ListWithValues()
	if err != nil || len(withValues) != 1 || withValues[0].Value != "sk-test-value" {
		t.Fatalf("the value changed without one: %+v, %v", withValues, err)
	}

	value := "sk-new-value"
	if _, err := store.Update(created.ID, AgentSecretUpdate{
		Name: "OPENAI_KEY", Description: "Renamed", Value: &value,
	}); err != nil {
		t.Fatal(err)
	}
	withValues, err = store.ListWithValues()
	if err != nil || len(withValues) != 1 || withValues[0].Value != "sk-new-value" {
		t.Fatalf("the value wasn't replaced: %+v, %v", withValues, err)
	}

	missing, err := store.Update("missing", AgentSecretUpdate{Name: "X", Description: "Y"})
	if !errors.Is(err, db.ErrNotFound) || missing != nil {
		t.Fatalf("missing update = %+v, %v", missing, err)
	}
}

func TestDeleteRemovesTheSecret(t *testing.T) {
	store, _ := newTestStore(t)
	created, err := store.Create(NewAgentSecret{Name: "TOKEN", Description: "One", Value: "v"})
	if err != nil {
		t.Fatal(err)
	}
	if err := store.Delete(created.ID); err != nil {
		t.Fatalf("delete = %v", err)
	}
	if err := store.Delete(created.ID); !errors.Is(err, db.ErrNotFound) {
		t.Fatalf("second delete = %v", err)
	}
	list, err := store.ListSecrets()
	if err != nil || len(list) != 0 {
		t.Fatalf("list = %+v, %v", list, err)
	}
}
