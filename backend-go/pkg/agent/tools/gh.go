package tools

import (
	"context"
	"fmt"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/llm"
)

// Aliases and extensions aren't built in, so they can't run with the token.
var ghCommands = map[string]bool{
	"api": true, "issue": true, "pr": true, "repo": true, "release": true, "run": true,
	"workflow": true, "label": true, "search": true, "status": true,
}

// They run git in gh's empty working folder, or delete or merge on the git host.
var refusedGhSubcommands = map[string]string{
	"repo clone":  "clone with run_github_command instead",
	"repo fork":   "it clones; fork with call_github_api instead",
	"repo sync":   "sync with run_github_command instead",
	"pr checkout": "check out the branch with run_github_command instead",
	"repo delete": "deleting a repository isn't allowed",
}

type tokenSource interface {
	Token() (string, error)
}

// GhRefusal returns why gh mustn't run with these arguments, or "".
func GhRefusal(args []string) string {
	if len(args) == 0 {
		return "Refused: give gh's arguments, e.g. [\"issue\", \"list\", \"-R\", \"owner/name\"]"
	}
	if !ghCommands[args[0]] {
		return fmt.Sprintf("Refused: gh %s isn't allowed. Allowed: api, issue, label, pr, release, repo, run, search, status, workflow", args[0])
	}
	if len(args) > 1 {
		if reason, refused := refusedGhSubcommands[args[0]+" "+args[1]]; refused {
			return fmt.Sprintf("Refused: gh %s %s: %s", args[0], args[1], reason)
		}
	}
	for _, arg := range args {
		if arg == "--hostname" || strings.HasPrefix(arg, "--hostname=") {
			return "Refused: gh only talks to github.com"
		}
	}
	return ""
}

// GhCommand runs gh in an empty temporary folder with a new config folder, so the
// sandbox's gh config, git config and repositories can't change what it does. The token
// is only in gh's environment, never on disk.
func GhCommand(args []string, token string) string {
	quoted := make([]string, 0, len(args))
	for _, arg := range args {
		quoted = append(quoted, shellQuote(arg))
	}
	return `dir=$(mktemp -d) && cd "$dir" && env GH_TOKEN=` + shellQuote(token) +
		` GH_CONFIG_DIR="$dir/config" GH_PROMPT_DISABLED=1 GH_NO_UPDATE_NOTIFIER=1` +
		` GH_PAGER=cat NO_COLOR=1 GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1` +
		` gh ` + strings.Join(quoted, " ") + `; status=$?; cd /; rm -rf "$dir"; exit $status`
}

// unquote drops a pair of quotes around an argument, which some models add even though
// arguments aren't run through a shell. Without it, gh sees "issue" and refuses the
// command.
func unquote(arg string) string {
	if len(arg) < 2 {
		return arg
	}
	first, last := arg[0], arg[len(arg)-1]
	if first == last && (first == '"' || first == '\'') {
		return arg[1 : len(arg)-1]
	}
	return arg
}

// RunGhCommand runs the GitHub CLI in the sandbox, authenticated for that call only.
func RunGhCommand() agent.ToolBinding {
	return agent.ToolBinding{
		Definition: llm.Tool{
			Type: "function",
			Function: llm.ToolFunction{
				Name:        "run_gh_command",
				Description: "Run the GitHub CLI (gh) in the sandbox, authenticated as the user, and return its exit code and output. Pass gh's arguments as a list, without `gh` or quotes around them; they aren't run through a shell, so pipes don't work. It runs in an empty folder, so always pass the repository with -R owner/name. Keep output small with --json <fields>, --jq and --limit, e.g. [\"issue\", \"list\", \"-R\", \"owner/name\", \"--state\", \"open\", \"--limit\", \"50\", \"--json\", \"number,title,labels\"]. Allowed commands: api, issue, label, pr, release, repo, run, search, status, workflow. Use run_github_command for git (clone, checkout, push).",
				Parameters: map[string]any{
					"type": "object",
					"properties": map[string]any{
						"args": map[string]any{
							"type":        "array",
							"items":       map[string]any{"type": "string"},
							"description": "gh's arguments, without `gh`",
						},
					},
					"required": []string{"args"},
				},
			},
		},
		Run: func(ctx context.Context, toolContext *agent.AgentContext, args map[string]any) (string, error) {
			raw, _ := args["args"].([]any)
			ghArgs := make([]string, 0, len(raw))
			for _, value := range raw {
				text, ok := value.(string)
				if !ok {
					return "Error: every argument must be a string", nil
				}
				ghArgs = append(ghArgs, unquote(text))
			}
			if problem := GhRefusal(ghArgs); problem != "" {
				return problem, nil
			}
			source, ok := toolContext.GitHelper.(tokenSource)
			if !ok {
				return "Error: gh only works with GitHub. Use call_github_api instead.", nil
			}
			token, err := source.Token()
			if err != nil {
				return "", err
			}
			if token == "" {
				return "Error: no GitHub token is set. Ask the user to add one in Settings.", nil
			}
			if err := EnsureSandbox(toolContext); err != nil {
				return "", err
			}
			result := toolContext.SandboxProvider.RunCommand(ctx, toolContext.TaskID, GhCommand(ghArgs, token))
			return FormatResult(result), nil
		},
	}
}
