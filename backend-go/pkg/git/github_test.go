package git

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/settings"
)

func TestGetPagesRejectsForeignLinkAndKeepsToken(t *testing.T) {
	var leakToken string
	leak := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		leakToken = r.Header.Get("Authorization")
		_ = json.NewEncoder(w).Encode([]map[string]any{{"ok": true}})
	}))
	defer leak.Close()

	api := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Query().Get("per_page") != "100" {
			t.Fatalf("expected per_page=100, got %q", r.URL.RawQuery)
		}
		if got := r.Header.Get("Authorization"); got != "Bearer test-token" {
			t.Fatalf("expected token on api request, got %q", got)
		}
		w.Header().Set("Link", "<"+leak.URL+"/page2>; rel=\"next\"")
		_ = json.NewEncoder(w).Encode([]map[string]any{{"full_name": "o/r", "default_branch": "main"}})
	}))
	defer api.Close()

	old := apiBaseURL
	apiBaseURL = api.URL
	defer func() { apiBaseURL = old }()

	h := NewGitHubHelper(func() (settings.GitHubConfig, error) {
		return settings.GitHubConfig{APIToken: "test-token"}, nil
	}, "", "")
	_, err := h.getPages(api.URL + "/user/repos")
	if err == nil {
		t.Fatal("expected foreign Link URL to be rejected")
	}
	if !strings.Contains(err.Error(), "Only "+api.URL+" URLs are allowed") {
		t.Fatalf("unexpected error: %v", err)
	}
	if leakToken != "" {
		t.Fatalf("token was sent to foreign host: %q", leakToken)
	}
}

func TestGetPagesFollowsValidatedNextLink(t *testing.T) {
	var calls int
	var firstAuth, secondAuth string
	api := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls++
		switch {
		case r.URL.Path == "/user/repos" && r.URL.Query().Get("page") == "":
			firstAuth = r.Header.Get("Authorization")
			w.Header().Set("Link", "<http://"+r.Host+"/user/repos?page=2>; rel=\"next\"")
			_ = json.NewEncoder(w).Encode([]map[string]any{{"full_name": "o/one", "default_branch": "main"}})
		case r.URL.Path == "/user/repos" && r.URL.Query().Get("page") == "2":
			secondAuth = r.Header.Get("Authorization")
			_ = json.NewEncoder(w).Encode([]map[string]any{{"full_name": "o/two", "default_branch": "dev"}})
		default:
			t.Fatalf("unexpected request %s", r.URL.String())
		}
	}))
	defer api.Close()

	old := apiBaseURL
	apiBaseURL = api.URL
	defer func() { apiBaseURL = old }()

	h := NewGitHubHelper(func() (settings.GitHubConfig, error) {
		return settings.GitHubConfig{APIToken: "test-token"}, nil
	}, "", "")
	pages, err := h.getPages(api.URL + "/user/repos")
	if err != nil {
		t.Fatalf("getPages: %v", err)
	}
	if len(pages) != 2 {
		t.Fatalf("expected 2 pages, got %d", len(pages))
	}
	if calls != 2 {
		t.Fatalf("expected 2 calls, got %d", calls)
	}
	if firstAuth != "Bearer test-token" || secondAuth != "Bearer test-token" {
		t.Fatalf("missing token on paginated requests: %q %q", firstAuth, secondAuth)
	}
}

func TestCheckAPIURLRejectsForeignHost(t *testing.T) {
	old := apiBaseURL
	apiBaseURL = "https://api.example.test"
	defer func() { apiBaseURL = old }()

	if err := CheckAPIURL("https://evil.test/user/repos"); err == nil {
		t.Fatal("expected foreign host to be rejected")
	}
	if err := CheckAPIURL("https://api.example.test/user/repos"); err != nil {
		t.Fatalf("expected api host to be allowed: %v", err)
	}
}

func TestGetPagesRejectsForeignRedirectLocation(t *testing.T) {
	var leakToken string
	leak := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		leakToken = r.Header.Get("Authorization")
		_ = json.NewEncoder(w).Encode([]map[string]any{{"ok": true}})
	}))
	defer leak.Close()

	api := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Location", leak.URL+"/page2")
		w.WriteHeader(http.StatusFound)
	}))
	defer api.Close()

	old := apiBaseURL
	apiBaseURL = api.URL
	defer func() { apiBaseURL = old }()

	h := NewGitHubHelper(func() (settings.GitHubConfig, error) {
		return settings.GitHubConfig{APIToken: "test-token"}, nil
	}, "", "")
	_, err := h.getPages(api.URL + "/user/repos")
	if err == nil {
		t.Fatal("expected foreign redirect to be rejected")
	}
	if leakToken != "" {
		t.Fatalf("token was sent to foreign redirect target: %q", leakToken)
	}
}
