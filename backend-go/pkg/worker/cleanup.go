package worker

import (
	"log/slog"
	"os"
	"os/signal"
	"strings"
	"sync/atomic"
	"syscall"
	"time"

	"github.com/danangan/capri/backend-go/pkg/config"
	"github.com/danangan/capri/backend-go/pkg/sandbox"
)

// The cleanup worker deletes the VMs and workspace folders of finished work once they
// have gone unused for this long, which is what makes a finished task's VM worth keeping.
const retentionHours = 24
const cleanupScanInterval = time.Hour

// CleanupWorker deletes the sandboxes no one has used for retentionHours, so a stopped
// task's VM isn't kept forever. One at a time, and its lifecycle is the worker's: the app
// starts it with the worker and stops it with the worker.
type CleanupWorker struct {
	Config config.Config
	// DeleteStale deletes the sandboxes unused for that many hours, and returns how many.
	DeleteStale func(hours float64) ([]string, error)
	// Between scans, which a test shortens.
	Interval time.Duration

	stopping atomic.Bool
}

func NewCleanupWorker(configuration config.Config) *CleanupWorker {
	return &CleanupWorker{
		Config:      configuration,
		DeleteStale: sandbox.DeleteStaleSandboxes,
		Interval:    cleanupScanInterval,
	}
}

// Start returns once stopped. A scan in progress finishes first, so it never leaves a
// sandbox half deleted.
func (w *CleanupWorker) Start() error {
	signals := make(chan os.Signal, 1)
	signal.Notify(signals, syscall.SIGINT, syscall.SIGTERM)
	defer signal.Stop(signals)
	go func() {
		for sig := range signals {
			slog.Info("Stopping the cleanup worker after the scan in progress", "signal", sig.String())
			w.Stop()
		}
	}()

	unlock, acquired := ProcessLock(strings.TrimSuffix(w.Config.DatabasePath, ".db")+".cleanup.lock", func() bool {
		return w.stopping.Load()
	})
	if !acquired {
		return nil
	}
	defer unlock()
	// Stop may have arrived while it waited for the lock
	if w.stopping.Load() {
		return nil
	}

	done := make(chan struct{})
	go func() {
		defer close(done)
		w.runCleanups()
	}()
	slog.Info("Cleanup worker ready")
	ticker := time.NewTicker(stopCheckSeconds * time.Second)
	defer ticker.Stop()
	for !w.stopping.Load() {
		select {
		case <-done:
			return nil
		case <-ticker.C:
		}
	}
	<-done
	return nil
}

// Stop ends it after the scan in progress, so nothing is left half deleted.
func (w *CleanupWorker) Stop() {
	w.stopping.Store(true)
}

func (w *CleanupWorker) runCleanups() {
	for !w.stopping.Load() {
		w.cleanup()
		w.waitUntil(time.Now().Add(w.Interval))
	}
}

func (w *CleanupWorker) cleanup() {
	defer func() {
		if recovered := recover(); recovered != nil {
			slog.Error("Failed to clean up the sandboxes", "panic", recovered)
		}
	}()
	deleted, err := w.DeleteStale(retentionHours)
	for _, id := range deleted {
		slog.Info("Deleted an unused sandbox", "id", id)
	}
	if err != nil {
		// A scan that fails shouldn't stop it: the next one may succeed
		slog.Warn("Could not clean up the sandboxes", "err", err)
	}
}

// waitUntil waits for until, or for it to stop.
func (w *CleanupWorker) waitUntil(until time.Time) {
	timeout := time.NewTimer(time.Until(until))
	defer timeout.Stop()
	check := time.NewTicker(stopCheckSeconds * time.Second)
	defer check.Stop()
	for !w.stopping.Load() {
		select {
		case <-check.C:
		case <-timeout.C:
			return
		}
	}
}

// RunCleanupWorker starts the cleanup worker with the app's database.
func RunCleanupWorker() int {
	configuration := config.Load()
	if err := NewCleanupWorker(configuration).Start(); err != nil {
		slog.Error("Cleanup worker stopped", "err", err)
		return 1
	}
	return 0
}
