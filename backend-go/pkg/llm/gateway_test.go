package llm

import (
	"os"
	"path/filepath"
	"testing"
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
