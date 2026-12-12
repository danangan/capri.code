package git

import (
	"fmt"
	"regexp"
	"strings"
)

// Shell operators separate commands or redirect output, and the newline ends a command.
// They must stay unquoted so chaining and redirections work.
var Operators = map[string]bool{
	"&&": true, "||": true, ";;": true, "|&": true, ";": true, "|": true, "&": true,
	"(": true, ")": true, "\n": true,
	">": true, ">>": true, ">|": true, "&>": true, "&>>": true,
	"<": true, "<<": true, "<<-": true, "<<<": true, ">&": true, "<&": true,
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

// Tokenize splits a shell command into words and operators, after quote removal. A
// newline is kept as the operator it is, so the command on the next line is read as its
// own command, and a heredoc's body is left out because it's data, not a command.
func Tokenize(command string) []string {
	words := Words(command)
	tokens := make([]string, 0, len(words))
	for _, word := range words {
		switch {
		case word.Raw:
			// A heredoc's body is data, and the shell never runs it
		case word.Operator:
			// A newline is an operator whose value is empty, so its text is kept
			tokens = append(tokens, word.Text)
		default:
			tokens = append(tokens, word.Value)
		}
	}
	return tokens
}

// Segments yields each command's words, with a redirection's file name left out so it
// isn't read as an argument.
func Segments(tokens []string) [][]string {
	var out [][]string
	var segment []string
	redirect := false
	for _, token := range tokens {
		if Operators[token] {
			if len(segment) > 0 {
				out = append(out, segment)
			}
			segment = nil
			redirect = redirects[token]
			continue
		}
		if redirect {
			redirect = false
			continue
		}
		segment = append(segment, token)
	}
	if len(segment) > 0 {
		out = append(out, segment)
	}
	return out
}

// assignment matches the NAME=value words a shell reads before it runs the command.
var assignment = regexp.MustCompile(`^[A-Za-z_][A-Za-z0-9_]*=`)

// CommandStart returns the index of a segment's command name, stepping over the
// NAME=value assignments and the keywords a shell reads before it runs the command, such
// as the then in `if true; then git push ...; fi` and the do in
// `for f in *.go; do git add "$f"; done`. keywords is the shell's own list, so this agrees
// with WordsCommandStart about where a command starts.
func CommandStart(segment []string) int {
	for i, token := range segment {
		if !assignment.MatchString(token) && !keywords[token] {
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

func dynamicRefspec(s string) bool {
	// Command, parameter, or variable expansion can construct a ref at runtime, so the
	// protected-branch check can't prove which branch the push will target.
	return strings.ContainsAny(s, "`$")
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
		if dynamicRefspec(refspec) || dynamicRefspec(destination) || (hasColon && dynamicRefspec(source)) {
			return "a push with a dynamically constructed refspec, since the target branch can't be verified"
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
		// `CI=1 git push ...` and `if true; then git push ...; fi` run git just
		// as `git push ...` does, so the NAME=value assignments and keywords in front
		// of the command's own name are stepped over before it is read
		args := segment[CommandStart(segment):]
		if len(args) == 0 || args[0] != "git" {
			continue
		}
		config, rest := splitGit(args)
		if len(rest) == 0 {
			continue
		}
		// If the subcommand is dynamically constructed, refuse fail-closed because it
		// might be push (or something risky). See issue #219.
		subcmd := rest[0]
		if strings.ContainsAny(subcmd, "$`") || strings.Contains(subcmd, "${") {
			return "Refused: the git subcommand is built while it runs, so it can't be checked safely. Write the git subcommand directly.", nil
		}
		if subcmd == "config" {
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
