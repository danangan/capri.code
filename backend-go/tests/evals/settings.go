// Package evals runs the task and chat agents end to end and grades them with
// deepeval-go. The tests need the `evals` build tag; see README.md.
package evals

import (
	"bufio"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
)

var (
	evalsDir    = sourceDir()
	DatasetPath = filepath.Join(evalsDir, ".dataset.json")
	FixturesDir = filepath.Join(evalsDir, "repo_fixtures")
	EnvFile     = filepath.Join(filepath.Dir(evalsDir), ".test.env")
)

const defaultContextWindow = 32_768

func sourceDir() string {
	_, file, _, _ := runtime.Caller(0)
	return filepath.Dir(file)
}

// LLMSettings is one LLM provider, read from `<PREFIX>_*` keys.
type LLMSettings struct {
	Provider      string
	Model         string
	APIKey        string
	BaseURL       string
	ContextWindow int
}

// MaxInputChars is half the judge's window at 2 chars/token, since code tokenizes
// poorly. The rest is for the metric's prompt and the response.
func (s LLMSettings) MaxInputChars() int { return s.ContextWindow }

// LoadSettings reads the settings with `prefix` from the environment, then EnvFile.
// providers lists the allowed providers; the first is the default.
func LoadSettings(prefix string, providers ...string) (LLMSettings, error) {
	file, err := readEnvFile(EnvFile)
	if err != nil {
		return LLMSettings{}, err
	}
	get := func(key string) string {
		if value := os.Getenv(prefix + key); value != "" {
			return value
		}
		return file[prefix+key]
	}
	s := LLMSettings{
		Provider: get("LLM_PROVIDER"), Model: get("LLM_MODEL"),
		APIKey: get("API_KEY"), BaseURL: get("API_BASE_URL"), ContextWindow: defaultContextWindow,
	}
	if s.Provider == "" {
		s.Provider = providers[0]
	}
	allowed := false
	for _, provider := range providers {
		allowed = allowed || s.Provider == provider
	}
	if !allowed {
		return s, fmt.Errorf("%sLLM_PROVIDER must be one of %s", prefix, strings.Join(providers, ", "))
	}
	for key, value := range map[string]string{"LLM_MODEL": s.Model, "API_KEY": s.APIKey, "API_BASE_URL": s.BaseURL} {
		if value == "" {
			return s, fmt.Errorf("set %s%s in %s", prefix, key, EnvFile)
		}
	}
	if window := get("CONTEXT_WINDOW"); window != "" {
		// Not the value in the error, which could be a secret in the wrong place
		if s.ContextWindow, err = strconv.Atoi(window); err != nil || s.ContextWindow <= 0 {
			return s, fmt.Errorf("%sCONTEXT_WINDOW must be a positive number", prefix)
		}
	}
	return s, nil
}

// readEnvFile reads KEY=value lines, ignoring blanks, comments, `export` and quotes. A
// missing file is empty.
func readEnvFile(path string) (map[string]string, error) {
	values := map[string]string{}
	file, err := os.Open(path)
	if os.IsNotExist(err) {
		return values, nil
	}
	if err != nil {
		return nil, err
	}
	defer file.Close()
	scanner := bufio.NewScanner(file)
	for scanner.Scan() {
		line := strings.TrimSpace(scanner.Text())
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		key, value, ok := strings.Cut(strings.TrimPrefix(line, "export "), "=")
		if !ok {
			continue
		}
		values[strings.TrimSpace(key)] = strings.Trim(strings.TrimSpace(value), `"'`)
	}
	return values, scanner.Err()
}
