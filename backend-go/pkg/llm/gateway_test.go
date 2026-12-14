package llm

import (
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestTheEndpointIsSavedNextToTheDatabase(t *testing.T) {
	directory := t.TempDir()
	database := filepath.Join(directory, "data", "capri-go.db")
	if err := os.MkdirAll(filepath.Dir(database), 0o700); err != nil {
		t.Fatal(err)
	}
	want := Endpoint{URL: "http://127.0.0.1:4321/v1", Token: "token"}
	if err := SaveEndpoint(database, want); err != nil {
		t.Fatal(err)
	}

	info, err := os.Stat(GatewayFile(database))
	if err != nil {
		t.Fatal(err)
	}
	if info.Mode().Perm() != 0o600 {
		t.Fatalf("mode = %v, want 0600", info.Mode().Perm())
	}
	got, err := LoadEndpoint(database)
	if err != nil {
		t.Fatal(err)
	}
	if got != want {
		t.Fatalf("endpoint = %+v, want %+v", got, want)
	}
}

func TestAMissingEndpointMeansTheGatewayIsNotRunning(t *testing.T) {
	_, err := LoadEndpoint(filepath.Join(t.TempDir(), "capri-go.db"))
	if _, ok := err.(*GatewayNotRunningError); !ok {
		t.Fatalf("error = %T, want GatewayNotRunningError", err)
	}
}

func TestAnInvalidEndpointFileIsNotUsed(t *testing.T) {
	for _, contents := range []string{`not json`, `{"url":"","token":""}`, `{"url":"http://127.0.0.1/v1"}`} {
		database := filepath.Join(t.TempDir(), "capri-go.db")
		if err := os.WriteFile(GatewayFile(database), []byte(contents), 0o600); err != nil {
			t.Fatal(err)
		}
		_, err := LoadEndpoint(database)
		if _, ok := err.(*GatewayNotRunningError); !ok {
			t.Fatalf("%q: error = %T, want GatewayNotRunningError", contents, err)
		}
	}
}

func TestAClosedPortMeansTheGatewayIsUnreachable(t *testing.T) {
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	url := "http://" + listener.Addr().String() + "/v1"
	listener.Close()
	_, err = ListGatewayModels(Endpoint{URL: url, Token: "token"}, time.Second)
	if _, ok := err.(*GatewayUnreachableError); !ok {
		t.Fatalf("error = %T %v, want GatewayUnreachableError", err, err)
	}
}

func TestListModelsWaitsForTheGatewayToStart(t *testing.T) {
	gatewayRetryDelay = time.Millisecond
	t.Cleanup(func() { gatewayRetryDelay = 250 * time.Millisecond })
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Write([]byte(`{"object":"list","data":[{"id":"opencode/iceman"}]}`))
	}))
	defer server.Close()
	attempts := 0
	client := NewLLMClient(func() (Endpoint, error) {
		attempts++
		if attempts < 3 {
			return Endpoint{}, &GatewayNotRunningError{LLMUnavailableError{Message: "not yet"}}
		}
		return Endpoint{URL: server.URL + "/v1", Token: "token"}, nil
	}, func() bool { return true }, nil)

	models, err := client.ListModels()
	if err != nil || len(models.Data) != 1 || attempts != 3 {
		t.Fatalf("models = %+v, err = %v, attempts = %d", models, err, attempts)
	}
}

func TestListModelsGivesUpOnAGatewayThatNeverStarts(t *testing.T) {
	gatewayStartupWait, gatewayRetryDelay = 20*time.Millisecond, time.Millisecond
	t.Cleanup(func() { gatewayStartupWait, gatewayRetryDelay = 10*time.Second, 250*time.Millisecond })
	client := NewLLMClient(func() (Endpoint, error) {
		return Endpoint{}, &GatewayNotRunningError{LLMUnavailableError{Message: "not yet"}}
	}, func() bool { return true }, nil)

	if _, err := client.ListModels(); err == nil {
		t.Fatal("err = nil, want the gateway's error")
	}
}
