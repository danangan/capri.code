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
		"if true; then git push --force origin main; fi",
		"for i in 1; do git push origin main; done",
		"while true; do git push --force origin main; break; done",
		"{ git push --force origin main; }",
		"! git push --force origin main",
		"time git push --force origin main",
		"if true; then git -c push.default=current push origin feature; fi",
		"git status\ngit push --force origin main",
		"git status\r\ngit push --force origin main",
		"git status\n\ngit push origin main",
		"cat <<EOF\nmessage\nEOF\ngit push --force origin main",
		"echo $(git push --force origin main)",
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
		"if true; then git push origin HEAD:capri/fix; fi",
		"{ git push origin feature; }",
		"for f in *.go; do git add \"$f\"; done",
		"time git status",
		"git status\n git status",
		"cat <<EOF\ngit push --force origin main\nEOF",
	}
	for _, command := range allowed {
		if problem, err := RefusedPush(command, protected); err != nil || problem != "" {
			t.Errorf("%q was refused: %s %v", command, problem, err)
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
		if got := Values(Words(c.command))[0]; got != c.want {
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
