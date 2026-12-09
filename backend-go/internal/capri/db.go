package capri

import (
	"log"
	"os"
	"os/signal"
	"syscall"

	"github.com/danangrahma/capri-backend-go/internal/capri/core/config"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/db"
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
		log.Printf("Could not check the database: %v", err)
		return 1
	}
	if needsUpgrade {
		if err := db.Upgrade(configuration.DatabasePath); err != nil {
			log.Printf("Could not upgrade the database: %v", err)
			return 1
		}
	}
	return 0
}
