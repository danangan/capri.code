package db

import (
	"os"
	"path/filepath"
	"testing"
)

func TestDatabaseIsEncryptedAndReopens(t *testing.T) {
	path := filepath.Join(t.TempDir(), "data", "test.db")
	store, err := NewBaseStore(path)
	if err != nil {
		t.Fatalf("open: %v", err)
	}
	if _, err := store.Engine.DB.Exec(
		`INSERT INTO system_data (key, value, created_at) VALUES ('k', 'v', ?)`, Now()); err != nil {
		t.Fatalf("insert: %v", err)
	}
	store.Engine.Close()
	enginesMu.Lock()
	delete(engines, path)
	enginesMu.Unlock()

	if IsPlaintext(path) {
		t.Fatal("the database is plaintext")
	}
	reopened, err := NewBaseStore(path)
	if err != nil {
		t.Fatalf("reopen: %v", err)
	}
	defer reopened.Engine.Close()
	var value string
	if err := reopened.Engine.DB.QueryRow(
		`SELECT value FROM system_data WHERE key = 'k'`).Scan(&value); err != nil {
		t.Fatalf("read: %v", err)
	}
	if value != "v" {
		t.Fatalf("value = %q", value)
	}
}

func TestDatabaseRequiresItsKey(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "test.db")
	store, err := NewBaseStore(path)
	if err != nil {
		t.Fatalf("open: %v", err)
	}
	store.Engine.Close()
	enginesMu.Lock()
	delete(engines, path)
	enginesMu.Unlock()
	if err := os.Remove(filepath.Join(dir, "test.key")); err != nil {
		t.Fatal(err)
	}
	if _, err := Connect(path, false, ""); err == nil {
		t.Fatal("opened without the key file")
	}
}

func TestSchemaState(t *testing.T) {
	path := filepath.Join(t.TempDir(), "test.db")
	store, err := NewBaseStore(path)
	if err != nil {
		t.Fatal(err)
	}
	defer store.Engine.Close()
	state, err := GetState(store.Engine)
	if err != nil {
		t.Fatal(err)
	}
	if state != StateCurrent {
		t.Fatalf("state = %v", state)
	}
	needsUpgrade, err := NeedsUpgrade(path)
	if err != nil {
		t.Fatal(err)
	}
	if needsUpgrade {
		t.Fatal("a new database needs an upgrade")
	}
}
