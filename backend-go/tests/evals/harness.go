package evals

import (
	"context"
	"fmt"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

const (
	Owner      = "agent"
	BaseBranch = "main"
	// Same Python as the sandbox VM (Debian 13), for the fixture repos' tests
	testImage      = "docker.io/library/python:3.13-slim"
	maxTestOutput  = 4000
	testRunTimeout = 5 * time.Minute
)

// PullRequestOutcome is the agent's pull request, if it opened one, and whether the
// repo's tests pass on its branch.
type PullRequestOutcome struct {
	URL         string
	Diff        string
	TestsPassed bool
	TestOutput  string
}

// Render is the output the judges see.
func (o PullRequestOutcome) Render(finalMessage string, maxDiffChars int) string {
	finalMessage = Truncate(finalMessage, MaxStepChars)
	if o.URL == "" {
		return fmt.Sprintf("Agent's final message:\n%s\n\nNo pull request was opened.", finalMessage)
	}
	tests := "FAILED"
	if o.TestsPassed {
		tests = "passed"
	}
	return fmt.Sprintf("Agent's final message:\n%s\n\nPull request: %s\nRepository tests on the PR branch: %s\n\nPull request diff:\n%s",
		finalMessage, o.URL, tests, Truncate(o.Diff, maxDiffChars))
}

func git(dir string, args ...string) error {
	command := exec.Command("git", append([]string{"-c", "user.name=eval", "-c", "user.email=eval@localhost"}, args...)...)
	command.Dir = dir
	if output, err := command.CombinedOutput(); err != nil {
		return fmt.Errorf("git %s: %w: %s", args[0], err, output)
	}
	return nil
}

// SeedRepo creates Owner/name from the fixture's files and returns its full name.
func SeedRepo(gitea *Gitea, fixture, name string) (string, error) {
	err := gitea.API(GiteaAgent, http.MethodPost, "/user/repos",
		map[string]any{"name": name, "default_branch": BaseBranch}, nil)
	if err != nil {
		return "", err
	}
	work, err := os.MkdirTemp("", "capri-eval-seed-")
	if err != nil {
		return "", err
	}
	defer os.RemoveAll(work)
	if err := os.CopyFS(work, os.DirFS(fixture)); err != nil {
		return "", err
	}
	// Bytecode a local test run left behind
	_ = filepath.WalkDir(work, func(path string, entry os.DirEntry, err error) error {
		if err == nil && entry.IsDir() && entry.Name() == "__pycache__" {
			os.RemoveAll(path)
			return filepath.SkipDir
		}
		return nil
	})
	for _, args := range [][]string{
		{"init", "-b", BaseBranch},
		{"add", "-A"},
		{"commit", "-m", "Initial commit"},
		{"push", gitea.CloneURL(Owner, name), BaseBranch},
	} {
		if err := git(work, args...); err != nil {
			return "", err
		}
	}
	repo := Owner + "/" + name
	return repo, waitForBranch(gitea, repo, BaseBranch)
}

// waitForBranch waits for Gitea to index a pushed branch; pull requests 404 until then.
func waitForBranch(gitea *Gitea, repo, branch string) error {
	deadline := time.Now().Add(30 * time.Second)
	for {
		_, status, err := gitea.GetText(GiteaAgent, "/repos/"+repo+"/branches/"+branch)
		if err == nil && status == http.StatusOK {
			return nil
		}
		if time.Now().After(deadline) {
			return fmt.Errorf("gitea never indexed %s@%s", repo, branch)
		}
		time.Sleep(500 * time.Millisecond)
	}
}

// runTests runs `python -m unittest` on the branch in a container, not on this computer.
func runTests(gitea *Gitea, repo, branch string) (bool, string, error) {
	work, err := os.MkdirTemp("", "capri-eval-tests-")
	if err != nil {
		return false, "", err
	}
	defer os.RemoveAll(work)
	owner, name, _ := strings.Cut(repo, "/")
	checkout := filepath.Join(work, "w")
	if err := git(work, "clone", "--depth=1", "--branch="+branch, gitea.CloneURL(owner, name), checkout); err != nil {
		return false, "", err
	}

	ctx, cancel := context.WithTimeout(context.Background(), testRunTimeout)
	defer cancel()
	id, err := runtimeCommand(ctx, "create", "--label", containerLabel, "--network", "none",
		testImage, "sh", "-c", "cd /w && python -m unittest 2>&1")
	if err != nil {
		return false, "", err
	}
	defer runtimeCommand(context.Background(), "rm", "--force", id)
	if _, err := runtimeCommand(ctx, "cp", checkout, id+":/w"); err != nil {
		return false, "", err
	}
	if _, err := runtimeCommand(ctx, "start", id); err != nil {
		return false, "", err
	}
	status, err := runtimeCommand(ctx, "wait", id)
	if err != nil {
		return false, "", err
	}
	output, err := runtimeCommand(ctx, "logs", id)
	if err != nil {
		return false, "", err
	}
	if len(output) > maxTestOutput {
		output = output[len(output)-maxTestOutput:]
	}
	code, err := strconv.Atoi(status)
	return err == nil && code == 0, output, nil
}

// InspectPullRequest finds the agent's pull request into BaseBranch and tests it.
func InspectPullRequest(gitea *Gitea, repo string) (PullRequestOutcome, error) {
	var pulls []struct {
		Number  int    `json:"number"`
		HTMLURL string `json:"html_url"`
		Base    struct {
			Ref string `json:"ref"`
		} `json:"base"`
		Head struct {
			Ref string `json:"ref"`
		} `json:"head"`
	}
	if err := gitea.API(GiteaAgent, http.MethodGet, "/repos/"+repo+"/pulls?state=all", nil, &pulls); err != nil {
		return PullRequestOutcome{}, err
	}
	for _, pull := range pulls {
		if pull.Base.Ref != BaseBranch {
			continue
		}
		diff, _, err := gitea.GetText(GiteaAgent, fmt.Sprintf("/repos/%s/pulls/%d.diff", repo, pull.Number))
		if err != nil {
			return PullRequestOutcome{}, err
		}
		passed, output, err := runTests(gitea, repo, pull.Head.Ref)
		if err != nil {
			return PullRequestOutcome{}, err
		}
		return PullRequestOutcome{URL: pull.HTMLURL, Diff: diff, TestsPassed: passed, TestOutput: output}, nil
	}
	return PullRequestOutcome{}, nil
}
