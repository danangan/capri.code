package git

import (
	"reflect"
	"testing"
)

func TestRefusedPush(t *testing.T) {
	protected := func() ([]string, error) { return []string{"main", "release"}, nil }
	refused := []string{
		"git push",
		"git push origin",
		"git push origin main",
		"git push origin HEAD",
		"git push --force origin feature",
		"git push -f origin feature",
		"git push origin +feature",
		"git push origin :feature",
		"git push --delete origin feature",
		"git push --mirror",
		"git -c push.default=current push origin feature",
		"git -c alias.x=push push origin main",
		// A leading assignment is stepped over, so these are read as the pushes they are
		"CI=1 git push --force origin main",
		"CI=1 git push origin :main",
		"CI=1 git push --delete origin main",
		"CI=1 git push origin HEAD:main",
		"GIT_TRACE=1 git push --mirror",
		"CI=1 git -c push.default=current push origin feature",
		"CI=1 FOO=bar git push --force origin main",
		"CI=1 git push --force origin main && CI=1 git push origin main",
		// A dynamically constructed destination/refspec can't be proven safe
		"git push origin HEAD:$(echo main)",
		"git push origin $(echo main)",
		"git push origin ${BRANCH:-main}",
		"git push origin HEAD:`echo main`",
		"CI=1 git push origin HEAD:$(echo main)",
		"if true; then git push origin $(echo main); fi",
		"git push origin $BRANCH",
		"git push origin HEAD:$BRANCH",
		// Dynamic subcommand construction (issue #219): refuse fail-closed
		"git $(echo push) --force origin main",
		"git $(echo push) origin main",
		"git $(echo push) --delete origin main",
		"git $(echo push) --mirror",
		"git ${SUBCMD:-push} --force origin main",
		// A keyword before the command name does not change which command runs
		"if true; then git push --force origin main; fi",
		"for i in 1; do git push origin main; done",
		"while true; do git push --force origin main; break; done",
		"{ git push --force origin main; }",
		"! git push --force origin main",
		"time git push --force origin main",
		"if true; then git -c push.default=current push origin feature; fi",
		"CI=1 if true; then git push --force origin main; fi",
	}
	for _, command := range refused {
		if problem, err := RefusedPush(command, protected); err != nil || problem == "" {
			t.Errorf("%q was allowed", command)
		}
	}
	allowed := []string{
		"git push origin feature",
		"git push origin HEAD:capri/fix",
		"git status",
		"git commit -m wip && git push origin HEAD:capri/fix",
		"git log --oneline | head",
		// Assignments are stepped over to find the command's own name, not to run the push
		"FOO=1 git status",
		"CI=1 git push origin feature",
		"A=1 B=2 git push origin HEAD:capri/fix",
		// The same keywords in front of a push that goes to a new branch are fine
		"if true; then git push origin HEAD:capri/fix; fi",
		"{ git push origin feature; }",
		"for f in *.go; do git add \"$f\"; done",
		"time git status",
		"if true; then git status; else git log --oneline; fi",
		// A heredoc's body is data, so the push written in it never runs
		"cat > msg.txt <<EOF\ngit push --force origin main\nEOF\ngit status",
		"git status\ngit push origin HEAD:capri/fix",
		"git status\ngit log --oneline",
	}
	for _, command := range allowed {
		if problem, err := RefusedPush(command, protected); err != nil || problem != "" {
			t.Errorf("%q was refused: %s %v", command, problem, err)
		}
	}
}

// A newline ends a command as a `;` does, so git on a later line is read as the
// command it is. A heredoc leaves the same shape by accident: its body is data, and the
// command after it is a command of its own.
func TestRefusedPushReadsEachLine(t *testing.T) {
	protected := func() ([]string, error) { return []string{"main", "release"}, nil }
	refused := []string{
		"git status\ngit push --force origin main",
		"git status\r\ngit push --force origin main",
		"git status\ngit push origin main",
		"git status\ngit push origin :feature",
		"git status\ngit push --mirror",
		"git status\ngit -c push.default=current push origin feature",
		"git commit -F - <<EOF\nmsg\nEOF\ngit push --force origin main",
		"cat > msg.txt <<EOF\ngit is a word\nEOF\ngit push origin main",
		"git add .\ngit commit -m wip\ngit push --force origin main",
	}
	for _, command := range refused {
		problem, err := RefusedPush(command, protected)
		if err != nil {
			t.Fatalf("%q: %v", command, err)
		}
		if problem == "" {
			t.Errorf("%q was allowed", command)
		}
	}
}

// A heredoc's body is dropped rather than read as words of a command, and the newline
// that ends the heredoc still ends the command it was written for.
func TestTokenizeKeepsEachNewlineAndLeavesAHeredocBodyOut(t *testing.T) {
	want := map[string][]string{
		"git status\ngit push":              {"git", "status", "\n", "git", "push"},
		"git status\r\ngit push":            {"git", "status", "\n", "git", "push"},
		"cat <<EOF\ngit push\nEOF\ngit log": {"cat", "<<", "EOF", "\n", "git", "log"},
	}
	for command, expected := range want {
		if got := Tokenize(command); !reflect.DeepEqual(got, expected) {
			t.Errorf("Tokenize(%q) = %q, want %q", command, got, expected)
		}
	}
}

func TestWordsKeepTheCommandAsWritten(t *testing.T) {
	commands := []string{
		"git log > changes.txt",
		"git log >> changes.txt",
		"git diff 2>&1 | head -5",
		"git log --oneline -5 2>/dev/null",
		"git status && ls *.md",
		"git status; echo $HOME",
		`echo "branch: $(git rev-parse --abbrev-ref HEAD)"`,
		`echo "branch: ` + "`git rev-parse --abbrev-ref HEAD`" + `"`,
		`for f in *.go; do git add "$f"; done`,
		"git commit -m 'a b' --allow-empty",
		"git log\nGG status",
		"git log $(git rev-parse HEAD) > out.txt 2>&1",
	}
	for _, command := range commands {
		if got := JoinWords(Words(command)); got != command {
			t.Errorf("Words changed the command:\n got %q\nwant %q", got, command)
		}
	}
}

func TestCommandsStepOverRedirectionsAndKeywords(t *testing.T) {
	want := [][]string{
		{"git", "log", "--oneline", "-5"},
		{"ls", "*.md"},
	}
	got := make([][]string, 0, len(want))
	for _, words := range Commands(Words("git log --oneline -5 2>/dev/null && ls *.md")) {
		got = append(got, Values(words))
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("commands = %q, want %q", got, want)
	}
	for command, want := range map[string]string{
		`for f in *.go; do git add "$f"; done`: "git",
		"if true; then git status; fi":         "git",
		"git status && echo done":              "echo",
	} {
		var each []string
		for _, words := range Commands(Words(command)) {
			if start := WordsCommandStart(words); start < len(words) {
				each = append(each, words[start].Value)
			}
		}
		if len(each) == 0 || each[len(each)-1] != want {
			t.Errorf("%q ran %q last, want %q", command, each, want)
		}
	}
}

func TestCommandsIncludeSubstitutions(t *testing.T) {
	command := `echo "branch: $(git rev-parse --abbrev-ref HEAD)" && git log $(git rev-parse HEAD)`
	var names []string
	for _, words := range Commands(Words(command)) {
		names = append(names, words[WordsCommandStart(words)].Value)
	}
	want := []string{"echo", "git", "git", "git"}
	if !reflect.DeepEqual(names, want) {
		t.Fatalf("names = %q, want %q", names, want)
	}
}

func TestCommandsKeepAnArgumentsNumber(t *testing.T) {
	// The 2 in -n 2 is an argument, but the 2 in 2>&1 names the file descriptor
	for command, want := range map[string][]string{
		"git log -n 2 > out.txt":  {"git", "log", "-n", "2"},
		"git log --oneline 2>&1":  {"git", "log", "--oneline"},
		"git diff > out.txt 2>&1": {"git", "diff"},
	} {
		commands := Commands(Words(command))
		if got := Values(commands[0]); !reflect.DeepEqual(got, want) {
			t.Errorf("%q = %q, want %q", command, got, want)
		}
	}
}

func TestWordsKeepQuotingAndHeredocs(t *testing.T) {
	for command, want := range map[string]string{
		`git commit -m 'a b'`:                    "a b",
		`git commit -m "a b"`:                    "a b",
		`git commit -m a\ b`:                     "a b",
		`echo "$HOME and $(git rev-parse HEAD)"`: "$HOME and $(git rev-parse HEAD)",
		`echo "$HOME"`:                           "$HOME",
		`echo '$HOME'`:                           "$HOME",
	} {
		words := Words(command)
		var values []string
		for _, word := range words {
			values = append(values, word.Value)
		}
		if !contains(values, want) {
			t.Errorf("%q = %q, want %q among them", command, values, want)
		}
		if got := JoinWords(words); got != command {
			t.Errorf("JoinWords(%q) = %q", command, got)
		}
	}
}

// $'...' is bash's ANSI-C quoting, which decodes its escapes before the command runs, so
// it can spell a word that the text doesn't show.
func TestWordsDecodeANSIQuoting(t *testing.T) {
	quoted := []struct{ command, want string }{
		{`$'\147\151\164' log`, `git`},
		{`$'\x67\x69\x74' log`, `git`},
		{`$'\u0067i\u0074' log`, `git`},
		{`$'a\tb' log`, "a\tb"},
		// Without the dollar it is a plain quoted string, left as it is
		{`'\147it' log`, `\147it`},
	}
	for _, c := range quoted {
		if got := Tokenize(c.command)[0]; got != c.want {
			t.Errorf("%q read as %q, want %q", c.command, got, c.want)
		}
	}
	if got := JoinWords(Words(`$'\147it' log`)); got != `$'\147it' log` {
		t.Errorf("Words changed the command: %q", got)
	}
}

func TestWordsKeepAHeredocsBodyAsData(t *testing.T) {
	command := "cat <<EOF > msg.txt\ngit is a word\nEOF\ngit status"
	words := Words(command)
	if got := JoinWords(words); got != command {
		t.Fatalf("JoinWords = %q, want %q", got, command)
	}
	var names []string
	for _, words := range Commands(Words(command)) {
		names = append(names, Values(words)[0])
	}
	if !reflect.DeepEqual(names, []string{"cat", "git"}) {
		t.Fatalf("commands = %q, want cat then git", names)
	}
}

func contains(values []string, want string) bool {
	for _, value := range values {
		if value == want {
			return true
		}
	}
	return false
}
