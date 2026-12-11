package db

import (
	"path/filepath"
	"testing"
	"time"
)

func TestCacheStoreKeepsFreshEntriesAndDropsExpiredOnes(t *testing.T) {
	store, err := NewCacheStore(filepath.Join(t.TempDir(), "cache.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer store.Engine.Close()

	if value, err := store.Get("missing"); err != nil || value != nil {
		t.Fatalf("missing = %v, %v", value, err)
	}

	future := ToText(nowPlus(10))
	if err := store.Set("a", "one", future); err != nil {
		t.Fatal(err)
	}
	if err := store.Set("a", "two", future); err != nil {
		t.Fatal(err)
	}
	value, err := store.Get("a")
	if err != nil || value == nil || *value != "two" {
		t.Fatalf("a = %v, %v", value, err)
	}

	if err := store.Set("b", "old", ToText(nowPlus(-10))); err != nil {
		t.Fatal(err)
	}
	value, err = store.Get("b")
	if err != nil || value != nil {
		t.Fatalf("b = %v, %v", value, err)
	}

	// Get removed the expired row, so CleanExpired only has to clear any others
	if err := store.Set("c", "old", ToText(nowPlus(-5))); err != nil {
		t.Fatal(err)
	}
	if err := store.CleanExpired(); err != nil {
		t.Fatal(err)
	}
	value, err = store.Get("c")
	if err != nil || value != nil {
		t.Fatalf("c = %v, %v", value, err)
	}
	value, err = store.Get("a")
	if err != nil || value == nil || *value != "two" {
		t.Fatalf("a after clean = %v, %v", value, err)
	}

	// Delete drops a fresh entry, and deleting it twice isn't an error
	if err := store.Delete("a"); err != nil {
		t.Fatal(err)
	}
	if value, err = store.Get("a"); err != nil || value != nil {
		t.Fatalf("a after delete = %v, %v", value, err)
	}
	if err := store.Delete("a"); err != nil {
		t.Fatal(err)
	}
}

// nowPlus keeps the test free of the time package and db.Now's fixed format.
func nowPlus(seconds int) time.Time { return time.Now().Add(time.Duration(seconds) * time.Second) }
