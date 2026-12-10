// Package logging sets up the process's default slog logger.
package logging

import (
	"io"
	"log/slog"
	"path/filepath"
	"strconv"
)

// Setup makes every log line, including the standard log package's, name the
// component and the file and line it comes from.
func Setup(w io.Writer, component string, debug bool) {
	level := slog.LevelInfo
	if debug {
		level = slog.LevelDebug
	}
	handler := slog.NewTextHandler(w, &slog.HandlerOptions{
		AddSource:   true,
		Level:       level,
		ReplaceAttr: shortSource,
	})
	slog.SetDefault(slog.New(handler).With("component", component))
}

// shortSource keeps the package folder and file, such as worker/worker.go:221.
func shortSource(_ []string, attr slog.Attr) slog.Attr {
	if attr.Key != slog.SourceKey {
		return attr
	}
	source, ok := attr.Value.Any().(*slog.Source)
	if !ok {
		return attr
	}
	file := filepath.Join(filepath.Base(filepath.Dir(source.File)), filepath.Base(source.File))
	return slog.String(slog.SourceKey, file+":"+strconv.Itoa(source.Line))
}
