package evals

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"os/exec"
	"strings"
	"sync"
	"time"
)

const (
	giteaImage = "docker.io/gitea/gitea:1.24"
	giteaPort  = "3000/tcp"
	// Marks the evals' containers, to find any a killed run left behind
	containerLabel = "capri-evals"
)

// ContainerRuntime is docker, or podman when docker isn't installed.
func ContainerRuntime() (string, error) {
	for _, name := range []string{"docker", "podman"} {
		if path, err := exec.LookPath(name); err == nil {
			return path, nil
		}
	}
	return "", fmt.Errorf("the evals need Docker or Podman running")
}

func runtimeCommand(ctx context.Context, args ...string) (string, error) {
	runtime, err := ContainerRuntime()
	if err != nil {
		return "", err
	}
	var stdout, stderr bytes.Buffer
	command := exec.CommandContext(ctx, runtime, args...)
	command.Stdout, command.Stderr = &stdout, &stderr
	if err := command.Run(); err != nil {
		return stdout.String(), fmt.Errorf("%s %s: %w: %s", runtime, args[0], err, stderr.String())
	}
	return strings.TrimSpace(stdout.String()), nil
}

type GiteaUser struct{ Username, Password, Email string }

var (
	GiteaAdmin = GiteaUser{"admin", "admin1234", "admin@localhost"}
	// The agent's account, which owns the repos it works on
	GiteaAgent = GiteaUser{"agent", "agent1234", "agent@localhost"}
)

// Gitea stands in for GitHub: the agents clone, push and open pull requests there.
type Gitea struct {
	ID   string
	URL  string
	port string

	mu     sync.Mutex
	tokens map[string]string
}

// StartGitea starts Gitea with its admin and agent users. Stop it after use.
func StartGitea(ctx context.Context) (*Gitea, error) {
	id, err := runtimeCommand(ctx, "run", "--detach", "--label", containerLabel,
		"--env", "GITEA__security__INSTALL_LOCK=true",
		"--env", "GITEA__service__DISABLE_REGISTRATION=true",
		"--publish", "127.0.0.1::3000", giteaImage)
	if err != nil {
		return nil, err
	}
	gitea := &Gitea{ID: id, tokens: map[string]string{}}
	if err := gitea.start(ctx); err != nil {
		gitea.Stop()
		return nil, err
	}
	return gitea, nil
}

func (g *Gitea) start(ctx context.Context) error {
	mapping, err := runtimeCommand(ctx, "port", g.ID, giteaPort)
	if err != nil {
		return err
	}
	// "127.0.0.1:55001", maybe followed by an IPv6 line
	first := strings.Split(mapping, "\n")[0]
	g.port = first[strings.LastIndex(first, ":")+1:]
	g.URL = "http://127.0.0.1:" + g.port
	deadline := time.Now().Add(2 * time.Minute)
	for {
		response, err := http.Get(g.URL + "/api/healthz")
		if err == nil {
			response.Body.Close()
			if response.StatusCode == http.StatusOK {
				break
			}
		}
		if time.Now().After(deadline) {
			return fmt.Errorf("gitea wasn't ready after 2 minutes")
		}
		time.Sleep(500 * time.Millisecond)
	}
	for _, user := range []GiteaUser{GiteaAdmin, GiteaAgent} {
		args := []string{"exec", "--user", "git", g.ID, "gitea", "admin", "user", "create",
			"--username", user.Username, "--password", user.Password, "--email", user.Email,
			"--must-change-password=false"}
		if user == GiteaAdmin {
			args = append(args, "--admin")
		}
		// Gitea refuses to run as root
		if _, err := runtimeCommand(ctx, args...); err != nil {
			return fmt.Errorf("creating Gitea user %s: %w", user.Username, err)
		}
	}
	return nil
}

func (g *Gitea) Stop() {
	if _, err := runtimeCommand(context.Background(), "rm", "--force", "--volumes", g.ID); err != nil {
		fmt.Fprintln(os.Stderr, err)
	}
}

// LimaURL is Gitea's address from inside a Lima VM, where the agent runs git.
func (g *Gitea) LimaURL() string { return "http://host.lima.internal:" + g.port }

func (g *Gitea) APIURL() string { return g.URL + "/api/v1" }

// CloneURL authenticates as the admin, who can push to every repo.
func (g *Gitea) CloneURL(owner, repo string) string {
	credentials := url.UserPassword(GiteaAdmin.Username, GiteaAdmin.Password).String()
	return fmt.Sprintf("http://%s@127.0.0.1:%s/%s/%s.git", credentials, g.port, owner, repo)
}

// Token is an all-scopes API token for the user, created once.
func (g *Gitea) Token(user GiteaUser) (string, error) {
	g.mu.Lock()
	defer g.mu.Unlock()
	if token, ok := g.tokens[user.Username]; ok {
		return token, nil
	}
	body, _ := json.Marshal(map[string]any{"name": "evals", "scopes": []string{"all"}})
	request, err := http.NewRequest(http.MethodPost, g.APIURL()+"/users/"+user.Username+"/tokens", bytes.NewReader(body))
	if err != nil {
		return "", err
	}
	request.SetBasicAuth(user.Username, user.Password)
	request.Header.Set("Content-Type", "application/json")
	var created struct {
		SHA1 string `json:"sha1"`
	}
	if err := doJSON(request, &created); err != nil {
		return "", err
	}
	g.tokens[user.Username] = created.SHA1
	return created.SHA1, nil
}

// API calls Gitea's API as the user. `path` is under /api/v1; the reply is decoded into
// `reply` unless it's nil.
func (g *Gitea) API(user GiteaUser, method, path string, payload, reply any) error {
	return g.request(user, method, g.APIURL()+path, payload, reply)
}

func (g *Gitea) request(user GiteaUser, method, url string, payload, reply any) error {
	token, err := g.Token(user)
	if err != nil {
		return err
	}
	var body io.Reader
	if payload != nil {
		encoded, err := json.Marshal(payload)
		if err != nil {
			return err
		}
		body = bytes.NewReader(encoded)
	}
	request, err := http.NewRequest(method, url, body)
	if err != nil {
		return err
	}
	request.Header.Set("Authorization", "token "+token)
	request.Header.Set("Content-Type", "application/json")
	return doJSON(request, reply)
}

// GetText is a GET whose reply isn't JSON, such as a diff.
func (g *Gitea) GetText(user GiteaUser, path string) (string, int, error) {
	token, err := g.Token(user)
	if err != nil {
		return "", 0, err
	}
	request, err := http.NewRequest(http.MethodGet, g.APIURL()+path, nil)
	if err != nil {
		return "", 0, err
	}
	request.Header.Set("Authorization", "token "+token)
	response, err := http.DefaultClient.Do(request)
	if err != nil {
		return "", 0, err
	}
	defer response.Body.Close()
	data, err := io.ReadAll(response.Body)
	return string(data), response.StatusCode, err
}

func doJSON(request *http.Request, reply any) error {
	client := &http.Client{Timeout: 30 * time.Second}
	response, err := client.Do(request)
	if err != nil {
		return err
	}
	defer response.Body.Close()
	data, err := io.ReadAll(response.Body)
	if err != nil {
		return err
	}
	if response.StatusCode >= 300 {
		return fmt.Errorf("%s %s: %s: %s", request.Method, request.URL.Path, response.Status, Truncate(string(data), 300))
	}
	if reply == nil || len(data) == 0 {
		return nil
	}
	return json.Unmarshal(data, reply)
}

// GiteaHelper is the agent's GitHelper, acting as GiteaAgent.
type GiteaHelper struct {
	Gitea *Gitea
}

func (h GiteaHelper) IdentityCommand(args []string) []string {
	out := []string{args[0], "-c", "user.name=capri", "-c", "user.email=capri@localhost"}
	return append(out, args[1:]...)
}

func (h GiteaHelper) AuthCommand(args []string) ([]string, error) {
	token, err := h.Gitea.Token(GiteaAgent)
	if err != nil {
		return nil, err
	}
	basic := base64.StdEncoding.EncodeToString([]byte(GiteaAgent.Username + ":" + token))
	auth := []string{
		args[0],
		"-c", fmt.Sprintf("http.%s/.extraheader=AUTHORIZATION: basic %s", h.Gitea.LimaURL(), basic),
	}
	return append(auth, h.IdentityCommand(args)[1:]...), nil
}

func (h GiteaHelper) Request(method, url string, payload any) (any, error) {
	var reply any
	err := h.Gitea.request(GiteaAgent, method, url, payload, &reply)
	return reply, err
}

func (h GiteaHelper) DefaultBranch(repo string) (string, error) {
	var info struct {
		DefaultBranch string `json:"default_branch"`
	}
	err := h.Gitea.API(GiteaAgent, http.MethodGet, "/repos/"+repo, nil, &info)
	return info.DefaultBranch, err
}
