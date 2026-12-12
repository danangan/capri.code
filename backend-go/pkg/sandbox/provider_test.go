package sandbox

import (
	"bytes"
	"errors"
	"log/slog"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

type failingDiscardProvider struct{ err error }

func (f *failingDiscardProvider) Discard(string) error { return f.err }
func (f *failingDiscardProvider) Stop(string) error    { return nil }

type failingStopProvider struct{ err error }

func (f *failingStopProvider) Discard(string) error { return nil }
func (f *failingStopProvider) Stop(string) error    { return f.err }

func withSandboxHooks(t *testing.T) {
	t.Helper()
	origLookPath := lookPath
	origNew := newSandboxDisposer
	origRemove := removeAll
	t.Cleanup(func() {
		lookPath = origLookPath
		newSandboxDisposer = origNew
		removeAll = origRemove
	})
}

func captureLog(t *testing.T) *bytes.Buffer {
	t.Helper()
	var buf bytes.Buffer
	logger := slog.New(slog.NewTextHandler(&buf, &slog.HandlerOptions{Level: slog.LevelDebug}))
	orig := slog.Default()
	slog.SetDefault(logger)
	t.Cleanup(func() { slog.SetDefault(orig) })
	return &buf
}

func TestDiscardSandboxReportsCreateError(t *testing.T) {
	withSandboxHooks(t)
	logs := captureLog(t)
	lookPath = func(string) (string, error) { return "/usr/bin/limactl", nil }
	newSandboxDisposer = func() (sandboxDisposer, error) { return nil, errors.New("boom") }

	DiscardSandbox("abc123")

	out := logs.String()
	if !strings.Contains(out, "Failed to create the sandbox provider for discard") || !strings.Contains(out, "boom") || !strings.Contains(out, "abc123") {
		t.Fatalf("expected logged error, got:\n%s", out)
	}
}

func TestDiscardSandboxReportsDiscardError(t *testing.T) {
	withSandboxHooks(t)
	logs := captureLog(t)
	lookPath = func(string) (string, error) { return "/usr/bin/limactl", nil }
	newSandboxDisposer = func() (sandboxDisposer, error) {
		return &failingDiscardProvider{err: errors.New("cannot discard")}, nil
	}

	DiscardSandbox("abc123")

	out := logs.String()
	if !strings.Contains(out, "Failed to discard the sandbox") || !strings.Contains(out, "cannot discard") || !strings.Contains(out, "abc123") {
		t.Fatalf("expected logged error, got:\n%s", out)
	}
}

func TestStopSandboxReportsStopError(t *testing.T) {
	withSandboxHooks(t)
	logs := captureLog(t)
	lookPath = func(string) (string, error) { return "/usr/bin/limactl", nil }
	newSandboxDisposer = func() (sandboxDisposer, error) { return &failingStopProvider{err: errors.New("cannot stop")}, nil }

	StopSandbox("abc123")

	out := logs.String()
	if !strings.Contains(out, "Failed to stop the sandbox") || !strings.Contains(out, "cannot stop") || !strings.Contains(out, "abc123") {
		t.Fatalf("expected logged error, got:\n%s", out)
	}
}

func TestStopSandboxReportsCreateError(t *testing.T) {
	withSandboxHooks(t)
	logs := captureLog(t)
	lookPath = func(string) (string, error) { return "/usr/bin/limactl", nil }
	newSandboxDisposer = func() (sandboxDisposer, error) { return nil, errors.New("boom") }

	StopSandbox("abc123")

	out := logs.String()
	if !strings.Contains(out, "Failed to create the sandbox provider for stop") || !strings.Contains(out, "boom") {
		t.Fatalf("expected logged error, got:\n%s", out)
	}
}

func TestDeleteSandboxReportsRemoveAllError(t *testing.T) {
	withSandboxHooks(t)
	logs := captureLog(t)
	lookPath = func(string) (string, error) { return "", errors.New("no limactl") } // discard no-ops
	removeAll = func(string) error { return errors.New("perm denied") }

	DeleteSandbox("abc123")

	out := logs.String()
	if !strings.Contains(out, "Failed to delete the sandbox workspace") || !strings.Contains(out, "perm denied") || !strings.Contains(out, "abc123") {
		t.Fatalf("expected logged error, got:\n%s", out)
	}
}

func TestDeleteSandboxRemovesWorkspace(t *testing.T) {
	withSandboxHooks(t)
	lookPath = func(string) (string, error) { return "", errors.New("no limactl") }
	root := t.TempDir()
	t.Setenv("CAPRI_DATA_DIR", root)
	// WorkspaceRoot() uses config.Load().DataDir which reads CAPRI_DATA_DIR.
	workspace := filepath.Join(WorkspaceRoot(), "deadbeef")
	if err := os.MkdirAll(workspace, 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(workspace, "file.txt"), []byte("x"), 0o600); err != nil {
		t.Fatal(err)
	}

	DeleteSandbox("deadbeef")

	if _, err := os.Stat(workspace); !os.IsNotExist(err) {
		t.Fatalf("workspace still exists, err=%v", err)
	}
}
