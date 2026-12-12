package tasks

import (
	"context"
	"errors"
	"path/filepath"
	"testing"
)

func TestMissingRunErrorsAreRunNotFound(t *testing.T) {
	path := filepath.Join(t.TempDir(), "runs.db")
	taskStore, err := NewTaskStore(path)
	if err != nil {
		t.Fatal(err)
	}
	runStore, err := NewRunStore(path)
	if err != nil {
		t.Fatal(err)
	}
	service := NewTaskService(taskStore, runStore)

	var missing *RunNotFoundError
	if _, err := service.GetRunLogs(context.Background(), "missing", 10, 0, "asc", ""); err == nil {
		t.Fatal("expected missing-run error for logs")
	} else if !errors.As(err, &missing) {
		t.Fatalf("logs err = %T %v, want RunNotFoundError", err, err)
	}

	missing = nil
	if _, err := service.SearchRunLogs(context.Background(), "missing", "x", 10, 0); err == nil {
		t.Fatal("expected missing-run error for search")
	} else if !errors.As(err, &missing) {
		t.Fatalf("search err = %T %v, want RunNotFoundError", err, err)
	}

	missing = nil
	if _, err := service.GetLatestRunLog(context.Background(), "missing"); err == nil {
		t.Fatal("expected missing-run error for latest log")
	} else if !errors.As(err, &missing) {
		t.Fatalf("latest err = %T %v, want RunNotFoundError", err, err)
	}
}
