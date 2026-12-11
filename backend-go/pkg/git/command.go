package git

import (
	"fmt"
	"regexp"
	"strings"
)

// Shell operators that separate commands. They must stay unquoted so chaining works.
var Operators = map[string]bool{
	"&&": true, "||": true, ";;": true, ";": true, "|": true, "&": true, "(": true, ")": true,
}

// Global git options that take a value as the next argument
var gitValueOptions = map[string]bool{
	"-c": true, "-C": true, "--git-dir": true, "--work-tree": true,
	"--namespace": true, "--super-prefix": true, "--config-env": true,
}

var pushValueOptions = map[string]bool{
	"-o": true, "--push-option": true, "--repo": true, "--receive-pack": true, "--exec": true,
}

// Config that can make a push do something its arguments don't show
var riskyConfig = []string{"alias.", "remote.", "push."}

var forceOptions = map[string]bool{"--force": true, "--force-with-lease": true}
var deleteOptions = map[string]bool{
	"--delete": true, "--mirror": true, "--prune": true, "--all": true, "--branches": true,
}

// Tokenize splits a shell command into words and operators.
func Tokenize(command string) []string {
	var tokens []string
	var current strings.Builder
	flush := func() {
		if current.Len() > 0 {
			tokens = append(tokens, current.String())
			current.Reset()
		}
	}
	runes := []rune(command)
	for i := 0; i < len(runes); i++ {
		char := runes[i]
		switch char {
		case ' ', '\t', '\n', '\r':
			flush()
		case '\'':
			i++
			for i < len(runes) && runes[i] != '\'' {
				current.WriteRune(runes[i])
				i++
			}
		case '"':
			i++
			for i < len(runes) && runes[i] != '"' {
				if runes[i] == '\\' && i+1 < len(runes) {
					i++
				}
				current.WriteRune(runes[i])
				i++
			}
		case '\\':
			if i+1 < len(runes) {
				i++
				current.WriteRune(runes[i])
			}
		case '&', '|', ';', '(', ')':
			flush()
			pair := string(char)
			if i+1 < len(runes) {
				pair = string(char) + string(runes[i+1])
			}
			if pair == "&&" || pair == "||" || pair == ";;" {
				tokens = append(tokens, pair)
				i++
			} else {
				tokens = append(tokens, string(char))
			}
		default:
			current.WriteRune(char)
		}
	}
	flush()
	return tokens
}

// Segments yields each command's words.
func Segments(tokens []string) [][]string {
	var out [][]string
	var segment []string
	for _, token := range tokens {
		if Operators[token] {
			if len(segment) > 0 {
				out = append(out, segment)
			}
			segment = nil
		} else {
			segment = append(segment, token)
		}
	}
	if len(segment) > 0 {
		out = append(out, segment)
	}
	return out
}

// assignment matches the NAME=value words a shell reads before it runs the command.
var assignment = regexp.MustCompile(`^[A-Za-z_][A-Za-z0-9_]*=`)

// CommandStart returns the index of a segment's command name, stepping over the
// NAME=value assignments a shell reads before it runs the command.
func CommandStart(segment []string) int {
	for i, token := range segment {
		if !assignment.MatchString(token) {
			return i
		}
	}
	return len(segment)
}

// splitGit returns the config keys set with -c or --config-env, and the subcommand with
// its arguments.
func splitGit(args []string) ([]string, []string) {
	var config []string
	i := 1
	for i < len(args) && strings.HasPrefix(args[i], "-") {
		option, attached, _ := strings.Cut(args[i], "=")
		value := ""
		if attached != "" {
			value = attached
		}
		if gitValueOptions[option] && attached == "" {
			if i+1 < len(args) {
				value = args[i+1]
			}
			i++
		}
		if option == "-c" || option == "--config-env" {
			key, _, _ := strings.Cut(value, "=")
			config = append(config, strings.ToLower(key))
		}
		i++
	}
	return config, args[i:]
}

func pushProblem(args []string, protected func() []string) string {
	var positional []string
	for i := 0; i < len(args); i++ {
		arg := args[i]
		option, _, _ := strings.Cut(arg, "=")
		if arg == "--" {
			positional = append(positional, args[i+1:]...)
			break
		}
		if forceOptions[option] {
			return "force-pushing"
		}
		if deleteOptions[option] {
			return fmt.Sprintf("`git push %s`, which can delete or overwrite remote branches", option)
		}
		if pushValueOptions[option] && !strings.Contains(arg, "=") {
			i++
		} else if strings.HasPrefix(arg, "-") && !strings.HasPrefix(arg, "--") {
			flags := strings.TrimPrefix(arg, "-")
			if strings.Contains(flags, "f") {
				return "force-pushing"
			}
			if strings.Contains(flags, "d") {
				return "deleting remote branches or tags"
			}
			if strings.HasSuffix(flags, "o") {
				i++
			}
		} else if !strings.HasPrefix(arg, "-") {
			positional = append(positional, arg)
		}
	}

	refspecs := positional
	if len(refspecs) > 0 {
		refspecs = refspecs[1:]
	}
	if len(refspecs) == 0 {
		return "a push without a branch, since it could go to the base branch"
	}
	for _, refspec := range refspecs {
		if strings.HasPrefix(refspec, "+") {
			return "force-pushing"
		}
		source, destination, hasColon := strings.Cut(refspec, ":")
		if hasColon && source == "" {
			return "deleting remote branches or tags"
		}
		if !hasColon {
			destination = source
		}
		destination = strings.TrimPrefix(destination, "refs/heads/")
		if destination == "HEAD" || destination == "@" {
			return "a push to HEAD, since it could go to the base branch"
		}
		for _, branch := range protected() {
			if destination == branch {
				return fmt.Sprintf("a push to %s, the base or default branch", destination)
			}
		}
	}
	return ""
}

// RefusedPush returns why the command is refused, if any of its git commands
// force-pushes, deletes remote refs, or pushes to a protected branch. protected is only
// called for pushes, and may return an error.
func RefusedPush(command string, protected func() ([]string, error)) (string, error) {
	for _, segment := range Segments(Tokenize(command)) {
		// `CI=1 git push ...` runs git just as `git push ...` does, so a
		// leading NAME=value is stepped over before the command's own name is read
		args := segment[CommandStart(segment):]
		if len(args) == 0 || args[0] != "git" {
			continue
		}
		config, rest := splitGit(args)
		if len(rest) > 0 && rest[0] == "config" {
			for _, arg := range rest[1:] {
				if strings.HasPrefix(strings.ToLower(arg), "alias.") {
					config = append(config, strings.ToLower(arg))
				}
			}
			rest = nil
		}
		var risky string
		for _, key := range config {
			for _, prefix := range riskyConfig {
				if strings.HasPrefix(key, prefix) {
					risky = key
					break
				}
			}
			if risky != "" {
				break
			}
		}
		problem := ""
		if risky != "" {
			problem = "setting " + risky
		} else if len(rest) > 0 && rest[0] == "push" {
			branches, err := protected()
			if err != nil {
				return "", err
			}
			problem = pushProblem(rest[1:], func() []string { return branches })
		} else {
			continue
		}
		if problem != "" {
			return fmt.Sprintf(
				"Refused: %s isn't allowed. Push your work to a new branch, such as `git push origin HEAD:capri/<short-name>`.",
				problem,
			), nil
		}
	}
	return "", nil
}

// WithIdentity runs a `git ...` argv under env with the author and committer set.
// Git's GIT_AUTHOR_* and GIT_COMMITTER_* variables beat user.name and user.email from
// any config or -c option, so the command can't commit as anyone else.
func WithIdentity(name, email string, args []string) []string {
	out := []string{
		"env",
		"GIT_AUTHOR_NAME=" + name, "GIT_AUTHOR_EMAIL=" + email,
		"GIT_COMMITTER_NAME=" + name, "GIT_COMMITTER_EMAIL=" + email,
	}
	return append(out, args...)
}
