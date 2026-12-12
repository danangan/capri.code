package tools

import (
	"context"
	"encoding/json"
	"fmt"
	"regexp"
	"slices"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/git"
	"github.com/danangan/capri/backend-go/pkg/llm"
)

// AddCreds applies auth to each `git` invocation in a (possibly chained) command, leaving
// the rest of the command as it was written, so redirections, globs, variables, `$(...)`
// and non-git commands keep working. Each invocation keeps its own arguments exactly as
// they were written: the words auth adds in front of the command replace the command's
// name, and everything else is left alone.
func AddCreds(command string, auth func([]string) ([]string, error)) (string, error) {
	words := git.Words(command)
	if err := addCreds(words, auth); err != nil {
		return "", err
	}
	return git.JoinWords(words), nil
}

// addCreds rewrites each git invocation's words in place. The commands inside a $(...) are
// rewritten too, and their text spliced back into the word that holds them.
func addCreds(words []git.Word, auth func([]string) ([]string, error)) error {
	for _, indices := range git.CommandWords(words) {
		command := make([]git.Word, 0, len(indices))
		for _, index := range indices {
			command = append(command, words[index])
		}
		name := git.WordsCommandStart(command)
		if name == len(command) || command[name].Value != "git" {
			continue
		}
		args := git.Values(command[name:])
		withCreds, err := auth(args)
		if err != nil {
			return err
		}
		before, kept := addedWords(withCreds, args)
		if !kept {
			return fmt.Errorf("auth rewrote the arguments of %q", args[0])
		}
		if len(before) == 0 {
			// Nothing to add, such as when creds are already there
			continue
		}
		// Only the command's name changes: the arguments stay as they were written
		words[indices[name]].Text = strings.Join(quoteAll(before), " ")
		words[indices[name]].Substs = nil
	}
	for i := range words {
		for j := len(words[i].Substs) - 1; j >= 0; j-- {
			span := words[i].Substs[j]
			inner := words[i].Text[span.Start:span.End]
			rewritten, err := AddCreds(inner, auth)
			if err != nil {
				return err
			}
			words[i].Text = words[i].Text[:span.Start] + rewritten + words[i].Text[span.End:]
		}
	}
	return nil
}

// addedWords returns the words auth added in front of the command's own arguments, and
// whether the arguments were kept as they were.
func addedWords(withCreds, args []string) ([]string, bool) {
	tail := args[1:]
	if len(withCreds) < len(tail) || !slices.Equal(withCreds[len(withCreds)-len(tail):], tail) {
		return nil, false
	}
	return withCreds[:len(withCreds)-len(tail)], true
}

// quoteAll quotes each argv element for the shell.
func quoteAll(args []string) []string {
	quoted := make([]string, 0, len(args))
	for _, arg := range args {
		quoted = append(quoted, shellQuote(arg))
	}
	return quoted
}

// git as a word, but not .git, .github or my-git
var gitWord = regexp.MustCompile(`(^|[^\w.-])git(\W|$)`)

// shellWords returns a command's words as the shell reads them, which is what a
// command actually runs: quotes and escapes are taken out, and each `$(...)` stays
// in its word.
func shellWords(command string) []string {
	var words []string
	for _, word := range git.Words(command) {
		if word.Operator || word.Raw {
			words = append(words, word.Text)
			continue
		}
		words = append(words, word.Value)
	}
	return words
}

// nestedReadings is how many times a command's words are read again. Each reading takes
// out one layer of quoting, so a name nested deeper than this is refused rather than
// let through.
const nestedReadings = 5

// mentionsGit reports whether words may run git, however its name is spelled. A quote or
// a backslash between two letters is something the shell takes out before it runs the
// word, so it reads the words the shell will and not the raw text: `g"i"t` and `'g'it`
// are `git`, which the raw text doesn't show.
//
// A word can hold a command of its own, which the shell runs with another layer of
// quoting taken out, as in `bash -c "g'i't push"`. The words are therefore read again
// as a command, until reading them changes nothing.
func mentionsGit(words []string) bool {
	joined := strings.Join(words, " ")
	for round := 0; round < nestedReadings; round++ {
		if gitWord.MatchString(joined) {
			return true
		}
		again := strings.Join(shellWords(joined), " ")
		if again == joined {
			return false
		}
		joined = again
	}
	return true
}

// identityRefusal refuses what could commit as someone other than Capri: --author, and
// git run any way but directly, such as sudo git, /usr/bin/git or bash -c "git ...". A git
// inside a $(...) runs as its own command, so it is checked, not refused.
func identityRefusal(command string) string {
	for _, words := range git.Commands(git.Words(command)) {
		start := git.WordsCommandStart(words)
		if start == len(words) {
			continue
		}
		args := git.Values(words[start:])
		if args[0] == "git" {
			for _, arg := range args[1:] {
				if arg == "--author" || strings.HasPrefix(arg, "--author=") {
					return "Refused: commits are authored as Capri, so don't pass --author"
				}
			}
			continue
		}
		// A command whose name is built while it runs can be git, so its identity can't
		// be checked: `$(echo g)$(echo it)`, `g$(echo it)` and `${GIT:-git}` all run
		// git, and none of them reads as git in the command's words (#189)
		if builtAtRunTime(words[start].Plain()) {
			return "Refused: the command's name is built while it runs, so it can't be checked. Write git directly"
		}
		// A git named anywhere else in a command runs through something other than the
		// command's own name, so its identity can't be checked
		plain := make([]string, 0, len(words))
		for _, word := range words {
			plain = append(plain, word.Plain())
		}
		if mentionsGit(plain) {
			return "Refused: start each git command with git, not through another command or path"
		}
	}
	return ""
}

// builtAtRunTime reports whether a command's name is written so that the shell builds it
// while it runs, as with a command substitution or a parameter expansion. Such a name is
// not the name the shell finally runs, so nothing about the command can be read from it.
func builtAtRunTime(name string) bool {
	return strings.ContainsAny(name, "$`")
}

func shellQuote(value string) string {
	if value == "" {
		return "''"
	}
	safe := true
	for _, char := range value {
		if !(char >= 'a' && char <= 'z' || char >= 'A' && char <= 'Z' || char >= '0' && char <= '9' || strings.ContainsRune("_@%+=:,./-", char)) {
			safe = false
			break
		}
	}
	if safe {
		return value
	}
	return "'" + strings.ReplaceAll(value, "'", `'\''`) + "'"
}

var errNoRepo = fmt.Errorf("no repo")

func refusal(toolContext *agent.AgentContext, command, repo string) string {
	// Protected branches are only looked up for a push, so other git commands work
	// without a repo.
	problem, err := git.RefusedPush(command, func() ([]string, error) {
		if repo == "" {
			return nil, errNoRepo
		}
		branch, err := toolContext.GitHelper.DefaultBranch(repo)
		if err != nil {
			return nil, err
		}
		branches := []string{branch}
		if toolContext.BaseBranch != nil {
			branches = append(branches, *toolContext.BaseBranch)
		}
		return branches, nil
	})
	if err == errNoRepo {
		return "Refused: set repo to the repository (owner/name) you push to"
	}
	if err != nil {
		return "Refused: couldn't look up the repository's default branch: " + err.Error()
	}
	return problem
}

// RunGithubCommand runs a git command in the sandbox.
func RunGithubCommand() agent.ToolBinding {
	return agent.ToolBinding{
		Definition: llm.Tool{
			Type: "function",
			Function: llm.ToolFunction{
				Name:        "run_github_command",
				Description: "Run a git command in the sandbox and return its exit code and output. Chained commands (&&, ;, |) work. Capri's commit identity is added to each git command; with require_creds, so are the git host's credentials. Set require_creds to true for clone, fetch, push, or any command that needs the git host. Set repo to the repository (owner/name) you push to when the task doesn't name one. Pushes must name the branch, and force-pushes, deleting remote branches or tags, and pushes to the base or default branch are refused. Pass command as it would be typed in a shell, without quotes around the whole command. Use run_gh_command for gh, and call_github_api for REST calls.",
				Parameters: map[string]any{
					"type": "object",
					"properties": map[string]any{
						"command":       map[string]any{"type": "string", "description": "The git command to run, without quotes around it"},
						"require_creds": map[string]any{"type": "boolean", "description": "Add the GitHub token and Capri's commit identity to each git command", "default": false},
						"repo":          map[string]any{"type": "string", "description": "The repository (owner/name) you push to, when the task doesn't name one"},
					},
					"required": []string{"command"},
				},
			},
		},
		Run: func(ctx context.Context, toolContext *agent.AgentContext, args map[string]any) (string, error) {
			command := unquote(stringArg(args, "command"))
			repo := stringArg(args, "repo")
			if repo == "" || repo == "null" {
				repo = toolContext.Repo
			}
			if problem := identityRefusal(command); problem != "" {
				return problem, nil
			}
			if problem := refusal(toolContext, command, repo); problem != "" {
				return problem, nil
			}
			if err := EnsureSandbox(toolContext); err != nil {
				return "", err
			}
			// Every commit is authored as Capri: the identity is set in the environment, which
			// beats any user.name or user.email the agent sets
			rewrite := func(args []string) ([]string, error) {
				return toolContext.GitHelper.IdentityCommand(args), nil
			}
			if requireCreds, _ := args["require_creds"].(bool); requireCreds {
				rewrite = toolContext.GitHelper.AuthCommand
			}
			rewritten, err := AddCreds(command, rewrite)
			if err != nil {
				return "", err
			}
			command = rewritten
			result := toolContext.SandboxProvider.RunCommand(ctx, toolContext.TaskID, command, nil)
			return FormatResult(result), nil
		},
	}
}

// CallGithubAPI calls the git host's REST API and returns the JSON response.
func CallGithubAPI() agent.ToolBinding {
	return agent.ToolBinding{
		Definition: llm.Tool{
			Type: "function",
			Function: llm.ToolFunction{
				Name:        "call_github_api",
				Description: "Call the git host's REST API (base URL given in the instructions) and return the JSON response. Doesn't need the sandbox. Use it to read a few files (GET <base>/repos/<repo>/contents/<path>?ref=<branch>, base64 content up to 1 MB, or a directory listing), issues and pull requests without cloning.",
				Parameters: map[string]any{
					"type": "object",
					"properties": map[string]any{
						"method":  map[string]any{"type": "string", "description": "The HTTP method"},
						"url":     map[string]any{"type": "string", "description": "The full API URL"},
						"payload": map[string]any{"type": "object", "description": "The JSON body, if any"},
					},
					"required": []string{"method", "url"},
				},
			},
		},
		Run: func(ctx context.Context, toolContext *agent.AgentContext, args map[string]any) (string, error) {
			var payload any
			if value, ok := args["payload"]; ok {
				payload = value
			}
			response, err := toolContext.GitHelper.Request(stringArg(args, "method"), stringArg(args, "url"), payload)
			if err != nil {
				response = map[string]any{"error": err.Error()}
			}
			data, err := json.Marshal(response)
			if err != nil {
				return fmt.Sprintf("%v", response), nil
			}
			return string(data), nil
		},
	}
}
