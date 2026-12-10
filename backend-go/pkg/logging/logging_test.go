package logging

import (
	"bytes"
	"log"
	"log/slog"
	"strings"
	"testing"
)

func TestSetupAddsTheComponentAndSource(t *testing.T) {
	previous := slog.Default()
	defer slog.SetDefault(previous)

	var out bytes.Buffer
	Setup(&out, "worker", false)
	slog.Error("Run failed", "run", "r1")
	log.Print("from the log package")
	slog.Debug("hidden")

	lines := strings.Split(strings.TrimSpace(out.String()), "\n")
	if len(lines) != 2 {
		t.Fatalf("got %d lines, want 2:\n%s", len(lines), out.String())
	}
	for _, want := range []string{"level=ERROR", "source=logging/logging_test.go:", `msg="Run failed"`, "component=worker", "run=r1"} {
		if !strings.Contains(lines[0], want) {
			t.Errorf("%q is missing %q", lines[0], want)
		}
	}
	if !strings.Contains(lines[1], "component=worker") || !strings.Contains(lines[1], "from the log package") {
		t.Errorf("the log package's line isn't structured: %q", lines[1])
	}
}
