// Package version mirrors capri/version.py. Only packaged builds write the VERSION file.
package version

import (
	"os"
	"strings"
)

func Get() string {
	if value := strings.TrimSpace(os.Getenv("CAPRI_VERSION")); value != "" {
		return value
	}
	for _, name := range []string{"VERSION", "../VERSION"} {
		if data, err := os.ReadFile(name); err == nil {
			return strings.TrimSpace(string(data))
		}
	}
	return ""
}
