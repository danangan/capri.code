package main

import (
	"log/slog"
	"os"
	"os/signal"
	"syscall"

	"github.com/danangan/capri/backend-go/pkg/config"
	"github.com/danangan/capri/backend-go/pkg/db"
)

// Migrate upgrades the database if it's from an older version of the app. On SIGTERM,
// exits before starting.
func Migrate() int {
	signals := make(chan os.Signal, 1)
	signal.Notify(signals, syscall.SIGTERM)
	go func() {
		<-signals
		os.Exit(1)
	}()

	configuration := config.Load()
	if moveLegacyData(configuration.DatabasePath) {
		deleteLegacyVMs()
	}
	needsUpgrade, err := db.NeedsUpgrade(configuration.DatabasePath)
	if err != nil {
		slog.Error("Could not check the database", "err", err)
		return 1
	}
	if needsUpgrade {
		if err := db.Upgrade(configuration.DatabasePath); err != nil {
			slog.Error("Could not upgrade the database", "err", err)
			return 1
		}
	}
	return 0
}
