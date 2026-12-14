package llm_gateway

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"errors"
	"log/slog"
	"net"
	"net/http"
	"net/url"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/danangan/capri/backend-go/pkg/config"
	"github.com/danangan/capri/backend-go/pkg/db"
	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/settings"
)

const host = "127.0.0.1"

// Longer than a reply usually takes to finish streaming, shorter than the app's wait
const shutdownTimeout = 8 * time.Second

// Run serves the gateway until SIGTERM or SIGINT. It keeps the port and token it had
// before, if it can, so the worker's runs in progress reach it again after a restart.
func Run() int {
	signals := make(chan os.Signal, 1)
	signal.Notify(signals, syscall.SIGTERM, syscall.SIGINT)
	defer signal.Stop(signals)

	configuration := config.Load()
	databasePath := configuration.DatabasePath
	if needsUpgrade, err := db.NeedsUpgrade(databasePath); err != nil {
		slog.Error("Could not check the database", "err", err)
		return 1
	} else if needsUpgrade {
		slog.Error("The database is from an older version. Run `capri db migrate` first.")
		return 1
	}
	store, err := settings.OpenUserConfigStore(databasePath)
	if err != nil {
		slog.Error("Could not open the settings", "err", err)
		return 1
	}

	previous, _ := llm.LoadEndpoint(databasePath)
	token := previous.Token
	if token == "" {
		if token, err = newToken(); err != nil {
			slog.Error("Could not create the gateway's token", "err", err)
			return 1
		}
	}
	listener, err := listen(previous.URL)
	if err != nil {
		slog.Error("Could not listen", "err", err)
		return 1
	}
	endpoint := llm.Endpoint{URL: "http://" + listener.Addr().String() + "/v1", Token: token}
	if err := llm.SaveEndpoint(databasePath, endpoint); err != nil {
		slog.Error("Could not save the gateway's endpoint", "err", err)
		return 1
	}

	server := &http.Server{Handler: New(token, store.GetProviders), ReadHeaderTimeout: 10 * time.Second}
	serverErrors := make(chan error, 1)
	go func() { serverErrors <- server.Serve(listener) }()
	slog.Info("LLM gateway ready", "url", endpoint.URL)

	select {
	case err := <-serverErrors:
		if err != nil && !errors.Is(err, http.ErrServerClosed) {
			slog.Error("The LLM gateway stopped", "err", err)
			return 1
		}
	case sig := <-signals:
		slog.Info("Stopping the LLM gateway", "signal", sig.String())
		ctx, cancel := context.WithTimeout(context.Background(), shutdownTimeout)
		defer cancel()
		_ = server.Shutdown(ctx)
	}
	return 0
}

// listen takes the previous port if it's free, otherwise any.
func listen(previousURL string) (net.Listener, error) {
	if parsed, err := url.Parse(previousURL); err == nil && parsed.Port() != "" {
		if listener, err := net.Listen("tcp", net.JoinHostPort(host, parsed.Port())); err == nil {
			return listener, nil
		}
	}
	return net.Listen("tcp", net.JoinHostPort(host, "0"))
}

func newToken() (string, error) {
	bytes := make([]byte, 32)
	if _, err := rand.Read(bytes); err != nil {
		return "", err
	}
	return hex.EncodeToString(bytes), nil
}
