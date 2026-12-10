package agent_secret

import (
	"bytes"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/security"
)

func TestEnvironmentLeavesOutNamesAShellCantSet(t *testing.T) {
	cipher := security.NewSecretCipher(bytes.Repeat([]byte("k"), security.KeyBytes), []byte("salt"))
	store, err := NewAgentSecretStore(t.TempDir()+"/test.db", cipher)
	if err != nil {
		t.Fatal(err)
	}
	for _, name := range []string{"OPENAI_API_KEY", "with-dash"} {
		if _, err := store.Create(NewAgentSecret{Name: name, Description: "test", Value: "value"}); err != nil {
			t.Fatal(err)
		}
	}
	environment, err := NewAgentSecretService(store).Environment()
	if err != nil {
		t.Fatal(err)
	}
	if len(environment) != 1 || environment[0].Name != "OPENAI_API_KEY" {
		t.Fatalf("environment = %+v", environment)
	}
	if environment[0].Value != "value" {
		t.Fatalf("the value is missing: %+v", environment)
	}
}
