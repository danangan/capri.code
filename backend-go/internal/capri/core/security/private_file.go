// Package security mirrors core/security: private files, secret encryption and log
// redaction.
package security

import (
	"os"
	"path/filepath"
)

// CreatePrivateFile creates a file that only the current user can read. It does
// nothing if it exists. Linking a complete file never overwrites another's or lets
// it read a partial one.
func CreatePrivateFile(path string, data []byte) error {
	if _, err := os.Stat(path); err == nil {
		return nil
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return err
	}
	temp, err := os.CreateTemp(filepath.Dir(path), ".private-*")
	if err != nil {
		return err
	}
	tempPath := temp.Name()
	defer os.Remove(tempPath)
	if err := temp.Chmod(0o600); err != nil {
		temp.Close()
		return err
	}
	if _, err := temp.Write(data); err != nil {
		temp.Close()
		return err
	}
	if err := temp.Close(); err != nil {
		return err
	}
	if err := os.Link(tempPath, path); err != nil && !os.IsExist(err) {
		return err
	}
	return nil
}
