package worker

import (
	"errors"
	"testing"
	"time"

	"github.com/danangan/capri/backend-go/pkg/config"
)

// startCleanup starts the cleanup worker with a scan that records each run.
func startCleanup(t *testing.T, scan func(hours float64) ([]string, error)) (*CleanupWorker, chan struct{}) {
	t.Helper()
	w := NewCleanupWorker(config.Config{DatabasePath: t.TempDir() + "/test.db"})
	w.DeleteStale = scan
	w.Interval = 20 * time.Millisecond
	done := make(chan struct{})
	go func() {
		defer close(done)
		if err := w.Start(); err != nil {
			t.Error(err)
		}
	}()
	return w, done
}

// The scan runs as soon as it starts, so a VM left by a crash goes without waiting an hour.
func TestCleanupWorkerScansWhenItStarts(t *testing.T) {
	calls := make(chan float64, 1)
	w, done := startCleanup(t, func(hours float64) ([]string, error) {
		select {
		case calls <- hours:
		default:
		}
		return nil, nil
	})
	defer func() {
		w.Stop()
		<-done
	}()
	select {
	case hours := <-calls:
		if hours != retentionHours {
			t.Fatalf("kept sandboxes for %v hours", hours)
		}
	case <-time.After(10 * time.Second):
		t.Fatal("the cleanup worker didn't scan")
	}
}

// Stop ends it after the scan in progress, so nothing is left half deleted.
func TestCleanupWorkerStops(t *testing.T) {
	w, done := startCleanup(t, func(float64) ([]string, error) { return nil, nil })
	w.Stop()
	select {
	case <-done:
	case <-time.After(10 * time.Second):
		t.Fatal("the cleanup worker didn't stop")
	}
}

// One failed scan, such as a database that another process holds, doesn't end it.
func TestCleanupWorkerScansAgainAfterAFailure(t *testing.T) {
	calls := make(chan int, 10)
	attempts := 0
	w, done := startCleanup(t, func(float64) ([]string, error) {
		attempts++
		calls <- attempts
		if attempts == 1 {
			return nil, errors.New("the database is locked")
		}
		return nil, nil
	})
	defer func() {
		w.Stop()
		<-done
	}()
	deadline := time.After(10 * time.Second)
	for attempts < 2 {
		select {
		case <-calls:
		case <-deadline:
			t.Fatalf("%d scans, want a second one", attempts)
		}
	}
}
