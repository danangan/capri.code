package security

import (
	"strings"
	"testing"
)

// A saved secret may not look like one, such as a password, so its exact value is
// removed instead of waiting for a pattern to find it.
func TestRedactValuesReplacesTheExactValues(t *testing.T) {
	got := RedactValues("the password is hunter2 and the key is sk-test", []string{"hunter2"})
	if strings.Contains(got, "hunter2") {
		t.Fatalf("the value is still there: %s", got)
	}
	if !strings.Contains(got, Placeholder) {
		t.Fatalf("the placeholder is missing: %s", got)
	}
	if !strings.Contains(got, "sk-test") {
		t.Fatalf("it replaced more than it was given: %s", got)
	}
}
