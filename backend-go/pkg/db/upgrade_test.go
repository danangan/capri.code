package db

import (
	"os"
	"path/filepath"
	"testing"
)

func TestUpgradeFromVersionFour(t *testing.T) {
	path := filepath.Join(t.TempDir(), "data", "test.db")
	engine, err := Connect(path, false, "")
	if err != nil {
		t.Fatal(err)
	}
	for i := 0; i < 4; i++ {
		for _, statement := range migrations[i].statements {
			if _, err := engine.DB.Exec(statement); err != nil {
				t.Fatalf("%s: %v", migrations[i].revision, err)
			}
		}
	}
	if _, err := engine.DB.Exec("PRAGMA user_version = 4"); err != nil {
		t.Fatal(err)
	}
	engine.Close()

	needsUpgrade, err := NeedsUpgrade(path)
	if err != nil {
		t.Fatal(err)
	}
	if !needsUpgrade {
		t.Fatal("version 4 doesn't need an upgrade")
	}
	if err := Upgrade(path); err != nil {
		t.Fatalf("upgrade: %v", err)
	}
	if _, err := os.Stat(BackupPath(path)); err != nil {
		t.Fatalf("backup: %v", err)
	}

	upgraded, err := Connect(path, false, "")
	if err != nil {
		t.Fatal(err)
	}
	defer upgraded.Close()
	rows, err := upgraded.DB.Query("PRAGMA table_info(runs)")
	if err != nil {
		t.Fatal(err)
	}
	columns := map[string]bool{}
	for rows.Next() {
		var cid int
		var name, kind string
		var notNull, primaryKey int
		var defaultValue any
		if err := rows.Scan(&cid, &name, &kind, &notNull, &defaultValue, &primaryKey); err != nil {
			t.Fatal(err)
		}
		columns[name] = true
	}
	rows.Close()
	if !columns["history"] || !columns["interruptions"] {
		t.Fatalf("columns = %+v", columns)
	}
	state, err := GetState(upgraded)
	if err != nil {
		t.Fatal(err)
	}
	if state != StateCurrent {
		t.Fatalf("state = %v", state)
	}
}
