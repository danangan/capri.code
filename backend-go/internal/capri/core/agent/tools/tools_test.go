package tools

import (
	"context"
	"net"
	"strings"
	"testing"

	"github.com/danangrahma/capri-backend-go/internal/capri/core/agent"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/api_integration"
)

func TestCalculator(t *testing.T) {
	tool := Calculator()
	cases := map[string]string{
		"6*7":             "42",
		"2 * (3 + 4) ^ 2": "98",
		"sqrt(16)":        "4",
		"1/2":             "0.5",
		"7 // 2":          "3",
		"7 % 4":           "3",
	}
	for expression, want := range cases {
		got, err := tool.Run(context.Background(), nil, map[string]any{"expression": expression})
		if err != nil {
			t.Fatalf("%q: %v", expression, err)
		}
		if got != want {
			t.Errorf("%q = %q, want %q", expression, got, want)
		}
	}
	got, _ := tool.Run(context.Background(), nil, map[string]any{"expression": "1/0"})
	if got != "Error: division by zero" {
		t.Errorf("1/0 = %q", got)
	}
}

func TestBuildURL(t *testing.T) {
	integration := api_integration.ApiIntegration{
		Name: "GitLab", BaseURL: "https://gitlab.example.com/api/v4",
	}
	valid := map[string]string{
		"/projects?per_page=5":                   "https://gitlab.example.com/api/v4/projects?per_page=5",
		"projects":                               "https://gitlab.example.com/api/v4/projects",
		"":                                       "https://gitlab.example.com/api/v4/",
		"https://GITLAB.example.com/api/v4/user": "https://GITLAB.example.com/api/v4/user",
	}
	for path, want := range valid {
		got, err := BuildURL(integration, path)
		if err != nil || got != want {
			t.Errorf("BuildURL(%q) = %q, %v; want %q", path, got, err, want)
		}
	}
	invalid := []string{
		"https://evil.example.com/api/v4/user",
		"https://gitlab.example.com.evil.com/api/v4",
		"https://token@evil.example.com/api/v4",
		"http://gitlab.example.com/api/v4/user",
		"https://gitlab.example.com/other",
		"https://gitlab.example.com/api/v4x",
		"/../../admin",
		"/a#fragment",
	}
	for _, path := range invalid {
		if _, err := BuildURL(integration, path); err == nil {
			t.Errorf("BuildURL(%q) was allowed", path)
		}
	}
}

func TestBuildCommandRejectsBadRequests(t *testing.T) {
	integration := api_integration.ApiIntegration{
		Name: "GitLab", BaseURL: "https://gitlab.example.com/api/v4", Secret: "secret",
	}
	url := "https://gitlab.example.com/api/v4/user"
	if _, err := BuildCommand(integration, url, "TRACE", nil, nil); err == nil {
		t.Error("TRACE was allowed")
	}
	if _, err := BuildCommand(integration, url, "GET", []string{"Authorization: Bearer x"}, nil); err == nil {
		t.Error("an Authorization header was allowed")
	}
	if _, err := BuildCommand(integration, url, "GET", []string{"X-A: 1\r\nX-B: 2"}, nil); err == nil {
		t.Error("a multi-line header was allowed")
	}
	command, err := BuildCommand(integration, url, "POST", []string{"Content-Type: application/json"}, stringPtr(`{"a":1}`))
	if err != nil {
		t.Fatal(err)
	}
	if !contains(command, "Authorization: Bearer secret") || !contains(command, "HTTP status: ") {
		t.Fatalf("command = %s", command)
	}
}

func TestAddCredsOnlyChangesGit(t *testing.T) {
	command := "echo hi && git clone https://github.com/a/b.git . | head"
	got, err := AddCreds(command, func(args []string) ([]string, error) {
		return append([]string{args[0], "-c", "cred"}, args[1:]...), nil
	})
	if err != nil {
		t.Fatal(err)
	}
	want := "echo hi && git -c cred clone https://github.com/a/b.git . | head"
	if got != want {
		t.Fatalf("got %q, want %q", got, want)
	}
}

func TestAddressAllowed(t *testing.T) {
	if AddressAllowed(nil) {
		t.Error("nil is allowed")
	}
	for _, address := range []string{"127.0.0.1", "10.0.0.1", "192.168.1.1", "::1", "169.254.1.1"} {
		if AddressAllowed(parseIP(address)) {
			t.Errorf("%s is allowed", address)
		}
	}
	if !AddressAllowed(parseIP("93.184.216.34")) {
		t.Error("a public address is blocked")
	}
}

func contains(text, part string) bool { return strings.Contains(text, part) }

func stringPtr(value string) *string { return &value }

func parseIP(value string) net.IP { return net.ParseIP(value) }

type fakeGit struct{}

func (fakeGit) Request(string, string, any) (any, error)    { return nil, nil }
func (fakeGit) AuthCommand(args []string) ([]string, error) { return args, nil }
func (fakeGit) DefaultBranch(string) (string, error)        { return "main", nil }

func TestNonPushGitCommandsWorkWithoutARepo(t *testing.T) {
	context := &agent.AgentContext{GitHelper: fakeGit{}}
	if got := refusal(context, "git status", ""); got != "" {
		t.Fatalf("git status was refused: %s", got)
	}
	if got := refusal(context, "git push origin feature", ""); !strings.Contains(got, "set repo") {
		t.Fatalf("a push without a repo = %q", got)
	}
	if got := refusal(context, "git push origin main", "o/r"); !strings.Contains(got, "base or default") {
		t.Fatalf("a push to main = %q", got)
	}
}
