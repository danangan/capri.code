package git

import (
	"bytes"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"sort"
	"strings"
	"time"

	"github.com/danangan/capri/backend-go/pkg/settings"
)

const BaseURL = "https://api.github.com"

var apiBaseURL = BaseURL

type GitHubUnavailableError struct{ Message string }

func (e *GitHubUnavailableError) Error() string { return e.Message }

type ForeignURLError struct{ Message string }

func (e *ForeignURLError) Error() string { return e.Message }

// CheckAPIURL keeps the token from being sent anywhere but the API, e.g. by a prompt
// injection.
func CheckAPIURL(rawURL string) error {
	parts, err := url.Parse(rawURL)
	if err != nil {
		return &ForeignURLError{fmt.Sprintf("Only %s URLs are allowed, not %s", apiBaseURL, rawURL)}
	}
	base, _ := url.Parse(apiBaseURL)
	if parts.Scheme != base.Scheme || parts.Host != base.Host || parts.User != nil {
		return &ForeignURLError{fmt.Sprintf("Only %s URLs are allowed, not %s", apiBaseURL, rawURL)}
	}
	return nil
}

// GitHubHelper implements the git helper protocol with a personal access token.
type GitHubHelper struct {
	GetConfig   func() (settings.GitHubConfig, error)
	AuthorName  string
	AuthorEmail string
}

func NewGitHubHelper(getConfig func() (settings.GitHubConfig, error), authorName, authorEmail string) *GitHubHelper {
	return &GitHubHelper{GetConfig: getConfig, AuthorName: authorName, AuthorEmail: authorEmail}
}

func (h *GitHubHelper) Token() (string, error) {
	config, err := h.GetConfig()
	if err != nil {
		return "", err
	}
	return config.APIToken, nil
}

func (h *GitHubHelper) getPages(rawURL string) ([]any, error) {
	token, err := h.Token()
	if err != nil {
		return nil, err
	}
	if err := CheckAPIURL(rawURL); err != nil {
		return nil, err
	}
	var pages []any
	next := rawURL + "?per_page=100"
	client := &http.Client{Timeout: 30 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error {
		return http.ErrUseLastResponse
	}}
	for next != "" {
		if err := CheckAPIURL(next); err != nil {
			return nil, err
		}
		request, err := http.NewRequest(http.MethodGet, next, nil)
		if err != nil {
			return nil, err
		}
		request.Header.Set("Accept", "application/vnd.github+json")
		request.Header.Set("Authorization", "Bearer "+token)
		response, err := client.Do(request)
		if err != nil {
			return nil, err
		}
		body, err := io.ReadAll(io.LimitReader(response.Body, 50<<20))
		location := response.Header.Get("Location")
		link := response.Header.Get("Link")
		response.Body.Close()
		if err != nil {
			return nil, err
		}
		if response.StatusCode >= 300 && response.StatusCode < 400 {
			if location == "" {
				return nil, fmt.Errorf("redirect with no Location header")
			}
			resolved, err := resolveLocation(next, location)
			if err != nil {
				return nil, err
			}
			next = resolved
			continue
		}
		if response.StatusCode >= 400 {
			return nil, fmt.Errorf("HTTP %d: %s", response.StatusCode, string(body))
		}
		var page any
		if err := json.Unmarshal(body, &page); err != nil {
			return nil, err
		}
		pages = append(pages, page)
		next = nextLink(link)
	}
	return pages, nil
}

func nextLink(header string) string {
	for _, part := range strings.Split(header, ",") {
		sections := strings.Split(part, ";")
		if len(sections) < 2 {
			continue
		}
		if strings.TrimSpace(sections[1]) != `rel="next"` {
			continue
		}
		return strings.Trim(strings.TrimSpace(sections[0]), "<>")
	}
	return ""
}

func resolveLocation(baseURL, ref string) (string, error) {
	base, err := url.Parse(baseURL)
	if err != nil {
		return "", err
	}
	parsed, err := url.Parse(ref)
	if err != nil {
		return "", err
	}
	return base.ResolveReference(parsed).String(), nil
}

// ListRepositories lists the repos the token's user can access, including organization
// repos.
func (h *GitHubHelper) ListRepositories() ([]Repository, error) {
	pages, err := h.getPages(apiBaseURL + "/user/repos")
	if err != nil {
		return nil, &GitHubUnavailableError{Message: err.Error()}
	}
	var repos []Repository
	for _, page := range pages {
		items, ok := page.([]any)
		if !ok {
			continue
		}
		for _, item := range items {
			var repo RepositoryResponse
			data, _ := json.Marshal(item)
			if json.Unmarshal(data, &repo) != nil || repo.Archived || repo.Disabled {
				continue
			}
			repos = append(repos, Repository{FullName: repo.FullName, DefaultBranch: repo.DefaultBranch})
		}
	}
	sort.SliceStable(repos, func(i, j int) bool {
		return strings.ToLower(repos[i].FullName) < strings.ToLower(repos[j].FullName)
	})
	if repos == nil {
		repos = []Repository{}
	}
	return repos, nil
}

// IdentityCommand adds the author identity to a `git ...` argv.
func (h *GitHubHelper) IdentityCommand(args []string) []string {
	return WithIdentity(h.AuthorName, h.AuthorEmail, args)
}

// AuthCommand adds credentials and author identity to a `git ...` argv.
func (h *GitHubHelper) AuthCommand(args []string) ([]string, error) {
	token, err := h.Token()
	if err != nil {
		return nil, err
	}
	basic := base64.StdEncoding.EncodeToString([]byte("x-access-token:" + token))
	withAuth := append([]string{args[0], "-c", "http.https://github.com/.extraheader=AUTHORIZATION: basic " + basic}, args[1:]...)
	return h.IdentityCommand(withAuth), nil
}

func (h *GitHubHelper) Request(method, rawURL string, payload any) (any, error) {
	token, err := h.Token()
	if err != nil {
		return nil, err
	}
	if err := CheckAPIURL(rawURL); err != nil {
		return nil, err
	}
	var body io.Reader
	if payload != nil {
		data, err := json.Marshal(payload)
		if err != nil {
			return nil, err
		}
		body = bytes.NewReader(data)
	}
	request, err := http.NewRequest(method, rawURL, body)
	if err != nil {
		return nil, err
	}
	request.Header.Set("Authorization", "Bearer "+token)
	request.Header.Set("Accept", "application/vnd.github+json")
	request.Header.Set("Content-Type", "application/json")
	client := &http.Client{Timeout: 30 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error {
		return http.ErrUseLastResponse
	}}
	response, err := client.Do(request)
	if err != nil {
		return nil, err
	}
	defer response.Body.Close()
	data, err := io.ReadAll(io.LimitReader(response.Body, 50<<20))
	if err != nil {
		return nil, err
	}
	if response.StatusCode >= 400 {
		return nil, fmt.Errorf("HTTP %d: %s", response.StatusCode, string(data))
	}
	var result any
	if err := json.Unmarshal(data, &result); err != nil {
		result := map[string]any{"status": response.StatusCode, "response": string(data)}
		if location := response.Header.Get("Location"); location != "" {
			result["location"] = location
		}
		return result, nil
	}
	return result, nil
}

func (h *GitHubHelper) DefaultBranch(repo string) (string, error) {
	result, err := h.Request(http.MethodGet, apiBaseURL+"/repos/"+repo, nil)
	if err != nil {
		return "", err
	}
	object, ok := result.(map[string]any)
	if !ok {
		return "", fmt.Errorf("unexpected response from GitHub")
	}
	branch, _ := object["default_branch"].(string)
	if branch == "" {
		return "", fmt.Errorf("GitHub didn't report a default branch")
	}
	return branch, nil
}
