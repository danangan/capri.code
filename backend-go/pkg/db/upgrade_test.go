package db

import (
	"fmt"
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
	if !columns["history"] || !columns["interruptions"] || !columns["model"] {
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

// A database at the revision before Head keeps its rows, and gets what Head adds.
func TestUpgradeFromThePreviousRevision(t *testing.T) {
	path := filepath.Join(t.TempDir(), "data", "test.db")
	engine, err := Connect(path, false, "")
	if err != nil {
		t.Fatal(err)
	}
	for i := 0; i < len(migrations)-1; i++ {
		for _, statement := range migrations[i].statements {
			if _, err := engine.DB.Exec(statement); err != nil {
				t.Fatalf("%s: %v", migrations[i].revision, err)
			}
		}
	}
	if _, err := engine.DB.Exec(fmt.Sprintf("PRAGMA user_version = %d", len(migrations)-1)); err != nil {
		t.Fatal(err)
	}
	if _, err := engine.DB.Exec(`INSERT INTO tasks (id, instruction, timeout_minutes, queued, created_at, updated_at)
		VALUES ('task', 'Do it', 15, 0, 'now', 'now')`); err != nil {
		t.Fatal(err)
	}
	engine.Close()

	if needsUpgrade, err := NeedsUpgrade(path); err != nil || !needsUpgrade {
		t.Fatalf("needs upgrade = %v, %v", needsUpgrade, err)
	}
	if err := Upgrade(path); err != nil {
		t.Fatalf("upgrade: %v", err)
	}
	upgraded, err := Connect(path, false, "")
	if err != nil {
		t.Fatal(err)
	}
	defer upgraded.Close()
	var tasks int
	if err := upgraded.DB.QueryRow("SELECT count(*) FROM tasks").Scan(&tasks); err != nil || tasks != 1 {
		t.Fatalf("tasks = %d, %v", tasks, err)
	}
	var pinned bool
	var pinnedAt *string
	if err := upgraded.DB.QueryRow("SELECT pinned, pinned_at FROM tasks WHERE id = 'task'").Scan(&pinned, &pinnedAt); err != nil || pinned || pinnedAt != nil {
		t.Fatalf("task after pin migration = pinned %v, pinned_at %v, %v", pinned, pinnedAt, err)
	}
	if _, err := upgraded.DB.Exec(`INSERT INTO agent_secrets (id, name, description, value, created_at, updated_at)
		VALUES ('secret', 'KEY', 'One', 'encrypted', 'now', 'now')`); err != nil {
		t.Fatalf("agent_secrets: %v", err)
	}
	var cacheTables int
	if err := upgraded.DB.QueryRow(`SELECT count(*) FROM sqlite_master
		WHERE type = 'table' AND name = 'cache'`).Scan(&cacheTables); err != nil || cacheTables != 1 {
		t.Fatalf("cache tables = %d, %v", cacheTables, err)
	}
	if state, err := GetState(upgraded); err != nil || state != StateCurrent {
		t.Fatalf("state = %v, %v", state, err)
	}
}

// A scheduled task saved with an empty time zone gets UTC when the database is upgraded.
func TestUpgradeGivesScheduledTasksATimezone(t *testing.T) {
	path := filepath.Join(t.TempDir(), "data", "test.db")
	engine, err := Connect(path, false, "")
	if err != nil {
		t.Fatal(err)
	}
	// Stop before the time zone migration, so the upgrade is what gives the
	// rows below their time zone.
	before := migrationIndex("0013_scheduled_task_timezone")
	if before < 0 {
		t.Fatal("time zone migration not found")
	}
	for i := 0; i < before; i++ {
		for _, statement := range migrations[i].statements {
			if _, err := engine.DB.Exec(statement); err != nil {
				t.Fatalf("%s: %v", migrations[i].revision, err)
			}
		}
	}
	if _, err := engine.DB.Exec(fmt.Sprintf("PRAGMA user_version = %d", before)); err != nil {
		t.Fatal(err)
	}
	for _, task := range []struct{ id, schedule, timezone *string }{
		{strPtr("empty"), strPtr("0 9 * * *"), strPtr("")},
		{strPtr("null"), strPtr("0 9 * * *"), nil},
		{strPtr("jakarta"), strPtr("0 9 * * *"), strPtr("Asia/Jakarta")},
		{strPtr("one-time"), nil, nil},
	} {
		if _, err := engine.DB.Exec(`INSERT INTO tasks
			(id, instruction, timeout_minutes, queued, schedule, timezone, created_at, updated_at)
			VALUES (?, ?, 15, 0, ?, ?, 'now', 'now')`,
			*task.id, *task.id, task.schedule, task.timezone); err != nil {
			t.Fatal(err)
		}
	}
	engine.Close()

	if err := Upgrade(path); err != nil {
		t.Fatalf("upgrade: %v", err)
	}
	upgraded, err := Connect(path, false, "")
	if err != nil {
		t.Fatal(err)
	}
	defer upgraded.Close()
	want := map[string]*string{
		"empty": strPtr("UTC"), "null": strPtr("UTC"), "jakarta": strPtr("Asia/Jakarta"),
		"one-time": nil,
	}
	for id, expected := range want {
		var timezone *string
		if err := upgraded.DB.QueryRow("SELECT timezone FROM tasks WHERE id = ?", id).Scan(&timezone); err != nil {
			t.Fatal(err)
		}
		if (timezone == nil) != (expected == nil) || (timezone != nil && *timezone != *expected) {
			t.Fatalf("task %s timezone = %v, want %v", id, timezone, expected)
		}
	}
}

func strPtr(value string) *string { return &value }

// migrationIndex is the position of the migration with this revision, or -1.
func migrationIndex(revision string) int {
	for i, m := range migrations {
		if m.revision == revision {
			return i
		}
	}
	return -1
}
