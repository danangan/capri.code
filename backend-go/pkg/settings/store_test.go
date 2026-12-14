package settings

import (
	"path/filepath"
	"testing"
	"time"
)

func TestMaxConcurrentRunsIsSavedAndDefaultsToOne(t *testing.T) {
	path := filepath.Join(t.TempDir(), "settings.db")
	store, err := OpenUserConfigStore(path)
	if err != nil {
		t.Fatal(err)
	}
	if got := store.Get().Worker.MaxConcurrentRuns; got != 1 {
		t.Fatalf("max_concurrent_runs = %d before it's set, want 1", got)
	}

	for _, runs := range []int{1, 3, 5} {
		if err := store.SaveWorker(WorkerConfig{MaxConcurrentRuns: runs}); err != nil {
			t.Fatal(err)
		}
		if got := store.Get().Worker.MaxConcurrentRuns; got != runs {
			t.Fatalf("max_concurrent_runs = %d, want %d", got, runs)
		}
	}

	// The agent's own settings keep the worker's
	if err := store.SaveAgent(AgentConfig{DefaultModel: nil, ContextWindows: map[string]int{}}); err != nil {
		t.Fatal(err)
	}
	if got := store.Get().Worker.MaxConcurrentRuns; got != 5 {
		t.Fatalf("max_concurrent_runs = %d after the agent's settings changed, want 5", got)
	}
}

// A database from a version without the setting, or one someone edited by hand, falls
// back to one run at a time instead of stopping the worker.
func TestMaxConcurrentRunsFallsBackWhenItIsNotValid(t *testing.T) {
	for _, saved := range []string{`{}`, `{"max_concurrent_runs":0}`, `{"max_concurrent_runs":11}`, `{"max_concurrent_runs":-2}`} {
		path := filepath.Join(t.TempDir(), "settings.db")
		store, err := OpenUserConfigStore(path)
		if err != nil {
			t.Fatal(err)
		}
		if err := store.DB.Exec(
			"INSERT OR REPLACE INTO user_config (id, config, updated_at) VALUES (1, ?, ?)",
			`{"worker": `+saved+`}`, "2026-01-01T00:00:00Z",
		).Error; err != nil {
			t.Fatal(err)
		}
		if got := store.Get().Worker.MaxConcurrentRuns; got != DefaultMaxConcurrentRuns {
			t.Errorf("%s gave max_concurrent_runs = %d, want %d", saved, got, DefaultMaxConcurrentRuns)
		}
	}
}

func TestValidMaxConcurrentRuns(t *testing.T) {
	for runs, want := range map[int]bool{-1: false, 0: false, 1: true, 5: true, 10: true, 11: false} {
		if got := ValidMaxConcurrentRuns(runs); got != want {
			t.Errorf("ValidMaxConcurrentRuns(%d) = %v, want %v", runs, got, want)
		}
	}
}

func TestUpdaterDefaultsOnAndItsCheckIsOnceADay(t *testing.T) {
	store, err := OpenUserConfigStore(filepath.Join(t.TempDir(), "settings.db"))
	if err != nil {
		t.Fatal(err)
	}
	if !store.Get().Updater.Enabled {
		t.Fatal("updater is disabled before it's ever saved")
	}

	now := time.Date(2026, 12, 10, 9, 0, 0, 0, time.UTC)
	for _, test := range []struct {
		at   time.Time
		want bool
	}{
		{now, true},
		{now, false},
		{now.Add(23*time.Hour + 59*time.Minute), false},
		{now.Add(24 * time.Hour), true},
	} {
		claimed, err := store.ClaimUpdaterCheck(test.at)
		if err != nil {
			t.Fatal(err)
		}
		if claimed != test.want {
			t.Errorf("check at %s = %v, want %v", test.at, claimed, test.want)
		}
	}
	if got := store.Get().Updater.LastCheckedAt; got == nil || !got.Equal(now.Add(24*time.Hour)) {
		t.Errorf("last check = %v, want %v", got, now.Add(24*time.Hour))
	}

	// Saving another section doesn't turn updates back on or reset their daily check.
	if err := store.SaveUpdater(UpdaterConfig{Enabled: false}); err != nil {
		t.Fatal(err)
	}
	if err := store.SaveSandbox(SandboxConfig{Enabled: true}); err != nil {
		t.Fatal(err)
	}
	if store.Get().Updater.Enabled {
		t.Fatal("a disabled updater was turned on")
	}
	claimed, err := store.ClaimUpdaterCheck(now.Add(100 * 24 * time.Hour))
	if err != nil {
		t.Fatal(err)
	}
	if claimed {
		t.Fatal("a disabled updater claimed a check")
	}
}

func TestQuitWarningDefaultsOffAndIsKeptByOtherSettings(t *testing.T) {
	store, err := OpenUserConfigStore(filepath.Join(t.TempDir(), "settings.db"))
	if err != nil {
		t.Fatal(err)
	}
	if store.Get().QuitWarning.Disabled {
		t.Fatal("quit warning is disabled before it's ever saved")
	}

	if err := store.SaveQuitWarning(QuitWarningConfig{Disabled: true}); err != nil {
		t.Fatal(err)
	}
	if !store.Get().QuitWarning.Disabled {
		t.Fatal("quit warning was not saved")
	}

	if err := store.SaveWorker(WorkerConfig{MaxConcurrentRuns: 2}); err != nil {
		t.Fatal(err)
	}
	if !store.Get().QuitWarning.Disabled {
		t.Fatal("another setting reset the quit warning")
	}
}

// The id lines are on until they are turned off, and saving another setting keeps them
// off.
func TestSignatureIDsDefaultsOnAndIsKeptByOtherSettings(t *testing.T) {
	store, err := OpenUserConfigStore(filepath.Join(t.TempDir(), "settings.db"))
	if err != nil {
		t.Fatal(err)
	}
	if !store.SignatureIDs() {
		t.Fatal("the id lines are off before anything is saved")
	}

	off := false
	if err := store.SaveGitHub(GitHubConfig{APIToken: "token", SignatureIDs: &off}); err != nil {
		t.Fatal(err)
	}
	if store.SignatureIDs() {
		t.Fatal("the id lines were not turned off")
	}

	if err := store.SaveProviders([]LLMProvider{{Name: "local", APIURL: "http://127.0.0.1:8080/v1", APIKey: "key"}}); err != nil {
		t.Fatal(err)
	}
	if store.SignatureIDs() {
		t.Fatal("another setting turned the id lines back on")
	}
}

// A GitHub section saved before the setting existed reads as on, since it has no value for
// it.
func TestSignatureIDsIsOnForAGitHubSectionWithoutIt(t *testing.T) {
	store, err := OpenUserConfigStore(filepath.Join(t.TempDir(), "settings.db"))
	if err != nil {
		t.Fatal(err)
	}
	if err := store.SaveGitHub(GitHubConfig{APIToken: "token"}); err != nil {
		t.Fatal(err)
	}
	if !store.SignatureIDs() {
		t.Fatal("a saved token without the setting turned the id lines off")
	}
}
