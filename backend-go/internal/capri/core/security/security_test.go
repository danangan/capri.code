package security

import (
	"path/filepath"
	"strings"
	"testing"
)

func TestSecretCipherRoundTrip(t *testing.T) {
	key, err := LoadOrCreateKey(filepath.Join(t.TempDir(), "test.key"))
	if err != nil {
		t.Fatal(err)
	}
	cipher := NewSecretCipher(key, []byte("salt"))
	encrypted, err := cipher.Encrypt("ghp_secret")
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(encrypted, "ghp_secret") {
		t.Fatal("the ciphertext contains the secret")
	}
	decrypted, err := cipher.Decrypt(encrypted)
	if err != nil {
		t.Fatal(err)
	}
	if decrypted != "ghp_secret" {
		t.Fatalf("decrypted = %q", decrypted)
	}
	other := NewSecretCipher(key, []byte("another salt"))
	if _, err := other.Decrypt(encrypted); err == nil {
		t.Fatal("another salt decrypted it")
	}
}

func TestRedact(t *testing.T) {
	cases := map[string]string{
		"token ghp_abcdefghijklmnopqrstuvwxyz0123456789": "token [REDACTED_SECRET]",
		"Authorization: Bearer abcdefgh12345":            "Authorization: Bearer [REDACTED_SECRET]",
		"API_KEY=supersecretvalue":                       "API_KEY=[REDACTED_SECRET]",
		"see https://user:hunter2@example.com/x":         "see https://user:[REDACTED_SECRET]@example.com/x",
		"nothing to hide":                                "nothing to hide",
	}
	for input, want := range cases {
		if got := Redact(input); got != want {
			t.Errorf("Redact(%q) = %q, want %q", input, got, want)
		}
	}
}
