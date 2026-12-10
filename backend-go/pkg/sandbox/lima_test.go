package sandbox

import (
	"strings"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/agent"
)

func testSecrets() []agent.SecretEnv {
	return []agent.SecretEnv{
		{Name: "OPENAI_API_KEY", Value: "sk-test-value"},
		{Name: "QUOTED", Value: "it's a test"},
	}
}

// The command line is visible in ps, the stdin it reads the secrets from isn't.
func TestWithSecretsLeavesTheValuesOutOfTheCommand(t *testing.T) {
	command := withSecrets(testSecrets(), "make test")
	if strings.Contains(command, "sk-test-value") || strings.Contains(command, "it's") {
		t.Fatalf("the command has a value: %s", command)
	}
	if !strings.HasSuffix(command, "make test") {
		t.Fatalf("the command doesn't run after the secrets are set: %s", command)
	}
}

// A command that leaves something running in the background would keep them otherwise.
func TestWithSecretsUnsetsThemBeforeTheCommand(t *testing.T) {
	command := withSecrets(testSecrets(), "npm start &")
	unset := strings.Index(command, "unset OPENAI_API_KEY QUOTED")
	if unset < 0 {
		t.Fatalf("the command doesn't unset them: %s", command)
	}
	if unset > strings.Index(command, "npm start") {
		t.Fatalf("the command unsets them after it runs: %s", command)
	}
}

func TestWithSecretsLeavesACommandAloneWithoutSecrets(t *testing.T) {
	if got := withSecrets(nil, "make test"); got != "make test" {
		t.Fatalf("got %q", got)
	}
}

// A value with a quote in it must still arrive as one word, unchanged.
func TestPreludeQuotesValuesTheShellKeepsIntact(t *testing.T) {
	got := prelude(testSecrets())
	for _, want := range []string{"export OPENAI_API_KEY='sk-test-value'", `export QUOTED='it'\''s a test'`} {
		if !strings.Contains(got, want) {
			t.Fatalf("prelude doesn't hold %q:\n%s", want, got)
		}
	}
}

func TestSetSecretEnvSortsThemAndKeepsACopy(t *testing.T) {
	provider := &LimaSandboxProvider{}
	secrets := []agent.SecretEnv{{Name: "B", Value: "2"}, {Name: "A", Value: "1"}}
	provider.SetSecretEnv(secrets)
	secrets[0].Value = "changed"
	got := prelude(provider.secrets)
	if strings.Contains(got, "changed") {
		t.Fatalf("the provider kept the caller's slice:\n%s", got)
	}
	if strings.Index(got, "export A=") > strings.Index(got, "export B=") {
		t.Fatalf("they aren't sorted:\n%s", got)
	}
}
