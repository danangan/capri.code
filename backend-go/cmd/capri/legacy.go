package main

// Moves what the app kept before it was renamed from loom.code to capri.

import (
	"log/slog"
	"os"
	"path/filepath"
	"regexp"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/sandbox"
)

const (
	legacyDirName = ".loom-code"
	legacyPrefix  = "loom-code."
)

// Sandboxes and base VMs. Their folders moved, so they can't be used again.
var legacyVM = regexp.MustCompile(`^loom-code-(sandbox|base)-[\w-]+$`)

// MoveLegacyData moves ~/.loom-code to ~/.capri, and renames loom-code.db and its key,
// journal and backups. Only for the default database path, and only once.
func moveLegacyData(databasePath string) bool {
	dataDir := filepath.Dir(databasePath)
	newDir := filepath.Dir(dataDir)
	oldDir := filepath.Join(filepath.Dir(newDir), legacyDirName)
	name := filepath.Base(databasePath)
	if (name != "capri.db" && name != "capri-go.db") ||
		filepath.Base(newDir) != ".capri" ||
		pathExists(newDir) ||
		!isDir(oldDir) {
		return false
	}
	slog.Info("Moving the old data folder", "from", oldDir, "to", newDir)
	if err := os.Rename(oldDir, newDir); err != nil {
		return false
	}
	if isDir(dataDir) {
		entries, err := os.ReadDir(dataDir)
		if err != nil {
			return true
		}
		for _, entry := range entries {
			if strings.HasPrefix(entry.Name(), legacyPrefix) {
				from := filepath.Join(dataDir, entry.Name())
				to := filepath.Join(dataDir, "capri."+strings.TrimPrefix(entry.Name(), legacyPrefix))
				_ = os.Rename(from, to)
			}
		}
	}
	return true
}

// deleteLegacyVMs is best effort: Lima may not be installed.
func deleteLegacyVMs() {
	output, err := sandbox.Limactl(0, "list", "--format={{.Name}}")
	if err != nil {
		slog.Warn("Could not list the old sandbox VMs", "err", err)
		return
	}
	for _, name := range strings.Fields(output) {
		if !legacyVM.MatchString(name) {
			continue
		}
		if _, err := sandbox.Limactl(0, "delete", "--force", name); err != nil {
			slog.Warn("Could not delete an old VM", "vm", name, "err", err)
		}
	}
}

func pathExists(path string) bool {
	_, err := os.Stat(path)
	return err == nil
}

func isDir(path string) bool {
	info, err := os.Stat(path)
	return err == nil && info.IsDir()
}
