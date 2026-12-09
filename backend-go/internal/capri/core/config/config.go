// Package config mirrors the Python backend's core/config.py. It reads the settings
// from the environment and CAPRI_ENV_FILE.
package config

import (
	"bufio"
	"os"
	"path/filepath"
	"strconv"
	"strings"
)

type Config struct {
	GitHubAuthorName  string
	GitHubAuthorEmail string
	Debug             bool
	// DataDir is the root of everything capri stores. The dev app sets CAPRI_DATA_DIR
	// to ~/.capri-dev so it never touches the installed app's data.
	DataDir string
	// APIServerConfig
	Host            string
	AllowedHosts    []string
	Port            int
	CORSOriginRegex string
	DatabasePath    string
	EnvFile         string
}

// Load mirrors Config()'s default factories and aliases.
func Load() Config {
	envFile := os.Getenv("CAPRI_ENV_FILE")
	if envFile == "" {
		envFile = ".env"
		// From source, the checkout's backend/.env is shared with the Python backend
		if _, err := os.Stat(envFile); err != nil {
			if _, err := os.Stat("../backend/.env"); err == nil {
				envFile = "../backend/.env"
			}
		}
	}
	fileEnv := readEnvFile(envFile)
	get := func(name string) string {
		if value := os.Getenv(name); value != "" {
			return value
		}
		return fileEnv[name]
	}

	home, _ := os.UserHomeDir()
	dataDir := firstNonEmpty(get("CAPRI_DATA_DIR"), get("data_dir"))
	if dataDir == "" {
		dataDir = filepath.Join(home, ".capri")
	}
	dataDir = expandHome(dataDir, home)

	// The Go backend keeps its own database. SQLCipher's file format differs between
	// the Go and Python bindings, and so does the secrets' encryption.
	// Not DATABASE_PATH: that's the Python backend's database, which this one can't read.
	databasePath := get("CAPRI_GO_DATABASE_PATH")
	if databasePath == "" {
		databasePath = filepath.Join(dataDir, "data", "capri-go.db")
	}
	if !filepath.IsAbs(databasePath) {
		databasePath = filepath.Join(filepath.Dir(envFile), databasePath)
	}

	port, err := strconv.Atoi(firstNonEmpty(get("PORT"), "8000"))
	if err != nil {
		port = 8000
	}

	allowedHosts := []string{"127.0.0.1", "localhost"}
	if hosts := get("CAPRI_ALLOWED_HOSTS"); hosts != "" {
		allowedHosts = nil
		for _, host := range strings.Split(hosts, ",") {
			if host = strings.TrimSpace(host); host != "" {
				allowedHosts = append(allowedHosts, host)
			}
		}
	}

	return Config{
		GitHubAuthorName:  firstNonEmpty(get("GH_AUTHOR_NAME"), "Capri"),
		GitHubAuthorEmail: firstNonEmpty(get("GH_AUTHOR_EMAIL"), "capri@users.noreply.github.com"),
		Debug:             truthy(get("DEBUG")),
		DataDir:           dataDir,
		Host:              firstNonEmpty(get("HOST"), "127.0.0.1"),
		AllowedHosts:      allowedHosts,
		Port:              port,
		CORSOriginRegex:   firstNonEmpty(get("CORS_ORIGIN_REGEX"), `^https?://(localhost|127\.0\.0\.1)(:\d+)?$`),
		DatabasePath:      databasePath,
		EnvFile:           envFile,
	}
}

func readEnvFile(path string) map[string]string {
	values := map[string]string{}
	file, err := os.Open(path)
	if err != nil {
		return values
	}
	defer file.Close()
	scanner := bufio.NewScanner(file)
	scanner.Buffer(make([]byte, 0, 64*1024), 1024*1024)
	for scanner.Scan() {
		line := strings.TrimSpace(scanner.Text())
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		line = strings.TrimPrefix(line, "export ")
		key, value, ok := strings.Cut(line, "=")
		if !ok {
			continue
		}
		value = strings.TrimSpace(value)
		if len(value) >= 2 && (value[0] == '"' || value[0] == '\'') && value[len(value)-1] == value[0] {
			value = value[1 : len(value)-1]
		}
		values[strings.TrimSpace(key)] = value
	}
	return values
}

func expandHome(path, home string) string {
	if path == "~" {
		return home
	}
	if strings.HasPrefix(path, "~/") {
		return filepath.Join(home, path[2:])
	}
	return path
}

func truthy(value string) bool {
	switch strings.ToLower(strings.TrimSpace(value)) {
	case "1", "true", "yes", "on":
		return true
	}
	return false
}

func firstNonEmpty(values ...string) string {
	for _, value := range values {
		if value != "" {
			return value
		}
	}
	return ""
}
