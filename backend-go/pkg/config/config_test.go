package config

import (
	"os"
	"path/filepath"
	"testing"
)

func TestMaxInterruptionsDefaultsToSix(t *testing.T) {
	t.Setenv("CAPRI_ENV_FILE", filepath.Join(t.TempDir(), "missing.env"))
	t.Setenv("CAPRI_MAX_INTERRUPTIONS", "")
	if got := Load().MaxInterruptions; got != 6 {
		t.Fatalf("MaxInterruptions = %d, want 6", got)
	}
}

func TestMaxInterruptionsComesFromTheEnvThenTheFile(t *testing.T) {
	dir := t.TempDir()
	env := filepath.Join(dir, ".env")
	if err := os.WriteFile(env, []byte("CAPRI_MAX_INTERRUPTIONS=9\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	t.Setenv("CAPRI_ENV_FILE", env)
	t.Setenv("CAPRI_MAX_INTERRUPTIONS", "")
	if got := Load().MaxInterruptions; got != 9 {
		t.Fatalf("from the file: %d, want 9", got)
	}

	t.Setenv("CAPRI_MAX_INTERRUPTIONS", "2")
	if got := Load().MaxInterruptions; got != 2 {
		t.Fatalf("from the environment: %d, want 2", got)
	}
}

func TestMaxInterruptionsZeroDisablesTheLimit(t *testing.T) {
	t.Setenv("CAPRI_ENV_FILE", filepath.Join(t.TempDir(), "missing.env"))
	t.Setenv("CAPRI_MAX_INTERRUPTIONS", "0")
	if got := Load().MaxInterruptions; got != 0 {
		t.Fatalf("MaxInterruptions = %d, want 0", got)
	}
}
