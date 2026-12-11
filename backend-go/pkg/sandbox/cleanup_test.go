package sandbox

import (
	"os"
	"path/filepath"
	"testing"
	"time"
)

// olderThan sets the folder's modification time, which is when it was last used.
func olderThan(t *testing.T, path string, age time.Duration) {
	t.Helper()
	when := time.Now().Add(-age)
	if err := os.Chtimes(path, when, when); err != nil {
		t.Fatal(err)
	}
}

func TestOnlyUnusedStoppedSandboxesAreStale(t *testing.T) {
	workspace := t.TempDir()
	cutoff := time.Now().Add(-24 * time.Hour)
	makeFolder := func(name string, age time.Duration) {
		path := filepath.Join(workspace, name)
		if err := os.MkdirAll(path, 0o700); err != nil {
			t.Fatal(err)
		}
		olderThan(t, path, age)
	}
	makeFolder("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa", 48*time.Hour)
	makeFolder("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb", 48*time.Hour)
	makeFolder("cccccccc-cccc-cccc-cccc-cccccccccccc", time.Minute)
	makeFolder("dddddddd-dddd-dddd-dddd-dddddddddddd", 48*time.Hour)
	makeFolder("eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee", 48*time.Hour)

	// The folders alone, then the VM states the test wants, so it doesn't need limactl
	sandboxes := findWorkspaces(workspace)
	sandboxes["aaaaaaaa-aaa"].VMStatus = "Stopped"
	sandboxes["bbbbbbbb-bbb"].VMStatus = "Running"
	sandboxes["cccccccc-ccc"].VMStatus = "Stopped"
	sandboxes["dddddddd-ddd"].VMStatus = "Stopped"
	sandboxes["eeeeeeee-eee"].VMStatus = ""
	inUse := map[string]bool{"dddddddd-ddd": true}

	got := staleKeys(sandboxes, inUse, cutoff)
	want := []string{"aaaaaaaa-aaa", "eeeeeeee-eee"}
	if len(got) != len(want) || got[0] != want[0] || got[1] != want[1] {
		t.Fatalf("stale = %v, want %v", got, want)
	}
}

// A folder used a moment ago stays, even if its VM is gone: the work may have only just
// ended.
func TestARecentlyUsedFolderIsNotStale(t *testing.T) {
	workspace := t.TempDir()
	folder := filepath.Join(workspace, "11111111-1111-1111-1111-111111111111")
	if err := os.MkdirAll(folder, 0o700); err != nil {
		t.Fatal(err)
	}
	olderThan(t, folder, 2*time.Hour)
	sandboxes := findWorkspaces(workspace)
	cutoff := time.Now().Add(-24 * time.Hour)
	if got := staleKeys(sandboxes, map[string]bool{}, cutoff); len(got) != 0 {
		t.Fatalf("stale = %v", got)
	}
}
