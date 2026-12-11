package git

import (
	"strings"
	"unicode"
)

// Word is one word or operator of a shell command, with the text it was written as.
type Word struct {
	Before   string // the whitespace before it, as it was written
	Text     string // the word as it was written, quotes and expansions included
	Value    string // the word after quote removal, which is what the shell passes on
	Operator bool   // whether it's an operator such as && or >, which ends a command
	Raw      bool   // text the shell reads as data, such as a heredoc's body
	Substs   []Span // the commands inside its $(...) or `...`, as spans of Text
}

// Span is a range of a word's text, such as the command inside a $(...) substitution.
type Span struct {
	Start int
	End   int
}

// Plain returns the word's text with the commands in its substitutions left out, so a
// word that only mentions git inside $(...) differs from one that names it itself.
func (w Word) Plain() string {
	text := w.Text
	for i := len(w.Substs) - 1; i >= 0; i-- {
		text = text[:w.Substs[i].Start] + " " + text[w.Substs[i].End:]
	}
	return text
}

// The shell's operators, longer ones first so that >> isn't read as two >.
var operators = []string{
	"&>>", "<<-", "<<<", "&&", "||", ";;", "|&", ">>", ">&", "<&", "&>", ">|",
	"<<", ";", "|", "&", "(", ")", ">", "<",
}

// Operators that are followed by a word the shell reads as a file or data, not a command.
var redirects = map[string]bool{
	">": true, ">>": true, ">|": true, "&>": true, "&>>": true, "<": true,
	"<<": true, "<<-": true, "<<<": true, ">&": true, "<&": true,
}

// The shell's reserved words that can come before a command, such as the do in
// `for f in *.go; do git add "$f"; done`.
var keywords = map[string]bool{
	"do": true, "then": true, "else": true, "elif": true, "if": true,
	"while": true, "until": true, "fi": true, "done": true, "esac": true,
	"!": true, "time": true, "{": true, "}": true,
}

// Words splits a shell command into its words and operators, keeping each word's text
// and the whitespace before it, so the command can be written back as it was.
func Words(command string) []Word {
	var words []Word
	var heredocs []string
	before := ""
	delimiter := false
	i := 0
	for i < len(command) {
		char := command[i]
		switch {
		case char == '\n':
			words = append(words, Word{Before: before, Text: "\n", Operator: true})
			before = ""
			i++
			// A heredoc's body is data, so it stays as one piece
			for _, heredoc := range heredocs {
				body, next := heredocBody(command, i, heredoc)
				words = append(words, Word{Text: body, Raw: true})
				i = next
			}
			heredocs, delimiter = nil, false
		case isSpace(char):
			start := i
			for i < len(command) && isSpace(command[i]) && command[i] != '\n' {
				i++
			}
			before += command[start:i]
		case isOperator(char):
			operator := operatorAt(command, i)
			words = append(words, Word{Before: before, Text: operator, Value: operator, Operator: true})
			before = ""
			i += len(operator)
			delimiter = operator == "<<" || operator == "<<-"
		default:
			word, next := scanWord(command, i)
			word.Before = before
			before = ""
			if delimiter {
				heredocs = append(heredocs, word.Value)
				delimiter = false
			}
			words = append(words, word)
			i = next
		}
	}
	return words
}

// JoinWords writes the words back as the command they were read from, with any changes
// made to their text.
func JoinWords(words []Word) string {
	var out strings.Builder
	for _, word := range words {
		out.WriteString(word.Before)
		out.WriteString(word.Text)
	}
	return out.String()
}

// Commands returns each command's words in order, with redirections left out, including
// the commands inside command substitutions such as $(git log).
func Commands(words []Word) [][]Word {
	var out [][]Word
	for _, indices := range CommandWords(words) {
		command := make([]Word, 0, len(indices))
		for _, index := range indices {
			command = append(command, words[index])
		}
		out = append(out, command)
		for _, index := range indices {
			for _, span := range words[index].Substs {
				out = append(out, Commands(Words(words[index].Text[span.Start:span.End]))...)
			}
		}
	}
	return out
}

// WordsCommandStart returns the index of the command's own name: the first word that
// isn't an environment assignment or a keyword such as do.
func WordsCommandStart(words []Word) int {
	for i, word := range words {
		if assignment.MatchString(word.Text) || keywords[word.Value] {
			continue
		}
		return i
	}
	return len(words)
}

// CommandWords returns each command's word indices, with redirections left out. A
// command's first word may be an environment assignment or a keyword such as do, which
// CommandStart steps over. The commands inside a $(...) substitution are not included:
// their text is separate.
func CommandWords(words []Word) [][]int {
	var out [][]int
	var command []int
	flush := func() {
		if len(command) > 0 {
			out = append(out, command)
			command = nil
		}
	}
	redirect := false
	for i, word := range words {
		if word.Operator || word.Raw {
			// A number written straight against a redirection names the file descriptor,
			// as in 2>&1, so it isn't an argument. With a space, as in -n 2 > out, it is.
			if word.Operator && redirects[word.Text] && word.Before == "" && len(command) > 0 {
				if last := command[len(command)-1]; isNumber(words[last].Value) {
					command = command[:len(command)-1]
				}
			}
			flush()
			redirect = word.Operator && redirects[word.Text]
			continue
		}
		if redirect {
			redirect = false
			continue
		}
		command = append(command, i)
	}
	flush()
	return out
}

// Values returns the words' values, which is what the shell passes to the command.
func Values(words []Word) []string {
	values := make([]string, 0, len(words))
	for _, word := range words {
		values = append(values, word.Value)
	}
	return values
}

// scanWord reads the word that starts at start, and the index after it.
func scanWord(command string, start int) (Word, int) {
	var text, value strings.Builder
	var substs []Span
	quote := byte(0)
	i := start
	for i < len(command) {
		char := command[i]
		if quote == 0 && endsWord(char) {
			break
		}
		switch {
		case quote == '\'':
			text.WriteByte(char)
			if char == '\'' {
				quote = 0
			} else {
				value.WriteByte(char)
			}
			i++
		case char == '\'' && quote == 0:
			quote = '\''
			text.WriteByte(char)
			i++
		case char == '"':
			if quote == '"' {
				quote = 0
			} else {
				quote = '"'
			}
			text.WriteByte(char)
			i++
		case char == '\\' && i+1 < len(command):
			text.WriteByte(char)
			text.WriteByte(command[i+1])
			// Inside double quotes, a backslash only quotes " \ $ and `
			if quote == '"' && !strings.ContainsRune("\"\\$`", rune(command[i+1])) {
				value.WriteByte(char)
			}
			value.WriteByte(command[i+1])
			i += 2
		case char == '$' && strings.HasPrefix(command[i:], "$(") && !strings.HasPrefix(command[i:], "$(("):
			inner, next := substitution(command, i+1)
			at := text.Len()
			text.WriteString("$(" + inner + ")")
			value.WriteString("$(" + inner + ")")
			substs = append(substs, Span{Start: at + 2, End: at + 2 + len(inner)})
			i = next + 1
		case char == '`':
			inner, next := backticks(command, i)
			at := text.Len()
			text.WriteString("`" + inner + "`")
			value.WriteString("`" + inner + "`")
			substs = append(substs, Span{Start: at + 1, End: at + 1 + len(inner)})
			i = next + 1
		case char == '$' && strings.HasPrefix(command[i:], "$'"):
			// ANSI-C quoting decodes its escapes before the shell runs the word, so
			// $'\147it' is the name it spells
			quoted, next := ansiC(command, i+2)
			text.WriteString(command[i:next])
			value.WriteString(quoted)
			i = next
		case char == '$' && strings.HasPrefix(command[i:], "${"):
			next := brace(command, i+1)
			text.WriteString(command[i:next])
			value.WriteString(command[i:next])
			i = next
		default:
			text.WriteByte(char)
			value.WriteByte(char)
			i++
		}
	}
	return Word{Text: text.String(), Value: value.String(), Substs: substs}, i
}

// ansiC decodes the escapes of the $'...' quoting whose first quote is at start, and
// returns what the shell reads and the index after the closing quote.
func ansiC(command string, start int) (string, int) {
	var out strings.Builder
	for i := start; i < len(command); i++ {
		switch command[i] {
		case '\'':
			return out.String(), i + 1
		case '\\':
			if i+1 >= len(command) {
				return out.String(), i + 1
			}
			decoded, width := ansiCEscape(command[i+1:])
			out.WriteString(decoded)
			i += width
		default:
			out.WriteByte(command[i])
		}
	}
	return out.String(), len(command)
}

// ansiCEscape decodes the escape that follows a backslash inside $'...'.
func ansiCEscape(rest string) (string, int) {
	if rest[0] >= '0' && rest[0] <= '7' {
		value, width := 0, 0
		for width < 3 && width < len(rest) && rest[width] >= '0' && rest[width] <= '7' {
			value = value*8 + int(rest[width]-'0')
			width++
		}
		return string(rune(value)), width
	}
	width := 0
	switch rest[0] {
	case 'x':
		width = 2
	case 'u':
		width = 4
	case 'U':
		width = 8
	}
	if width > 0 {
		value, read := 0, 1
		for read <= width && read < len(rest) {
			digit := strings.IndexRune("0123456789abcdef", unicode.ToLower(rune(rest[read])))
			if digit < 0 {
				break
			}
			value = value*16 + digit
			read++
		}
		if read == 1 {
			return rest[:1], 1
		}
		return string(rune(value)), read
	}
	switch rest[0] {
	case 'a':
		return "\a", 1
	case 'b':
		return "\b", 1
	case 'e', 'E':
		return "\x1b", 1
	case 'f':
		return "\f", 1
	case 'n':
		return "\n", 1
	case 'r':
		return "\r", 1
	case 't':
		return "\t", 1
	case 'v':
		return "\v", 1
	}
	return rest[:1], 1
}

// substitution returns the command inside the $( whose ( is at open, and the index of its
// closing ).
func substitution(command string, open int) (string, int) {
	depth := 0
	for i := open; i < len(command); i++ {
		switch command[i] {
		case '(':
			depth++
		case ')':
			depth--
			if depth == 0 {
				return command[open+1 : i], i
			}
		case '\\':
			i++
		case '\'', '"':
			i = closingQuote(command, i)
		}
	}
	return command[open+1:], len(command)
}

// backticks returns the command inside the ` at open, and the index of its closing
// backtick.
func backticks(command string, open int) (string, int) {
	for i := open + 1; i < len(command); i++ {
		switch command[i] {
		case '\\':
			i++
		case '`':
			return command[open+1 : i], i
		}
	}
	return command[open+1:], len(command)
}

// brace returns the index after the } that closes the ${ at open.
func brace(command string, open int) int {
	depth := 0
	for i := open; i < len(command); i++ {
		switch command[i] {
		case '{':
			depth++
		case '}':
			depth--
			if depth == 0 {
				return i + 1
			}
		case '\\':
			i++
		}
	}
	return len(command)
}

// closingQuote returns the index of the quote that closes the one at open.
func closingQuote(command string, open int) int {
	quote := command[open]
	for i := open + 1; i < len(command); i++ {
		if command[i] == '\\' && quote == '"' {
			i++
			continue
		}
		if command[i] == quote {
			return i
		}
	}
	return len(command) - 1
}

// heredocBody returns the heredoc's body from start, up to and including the line that is
// just its delimiter, and the index after it.
func heredocBody(command string, start int, delimiter string) (string, int) {
	i := start
	for i < len(command) {
		end := strings.IndexByte(command[i:], '\n')
		if end < 0 {
			return command[start:], len(command)
		}
		line := command[i : i+end]
		i += end + 1
		if strings.TrimSpace(line) == delimiter {
			return command[start:i], i
		}
	}
	return command[start:], len(command)
}

// operatorAt returns the operator at start.
func operatorAt(command string, start int) string {
	for _, operator := range operators {
		if strings.HasPrefix(command[start:], operator) {
			return operator
		}
	}
	return ""
}

func isSpace(char byte) bool {
	return char == ' ' || char == '\t' || char == '\r'
}

// isNumber reports whether the word is all digits, such as the 2 in 2>&1.
func isNumber(word string) bool {
	if word == "" {
		return false
	}
	for i := 0; i < len(word); i++ {
		if word[i] < '0' || word[i] > '9' {
			return false
		}
	}
	return true
}

// endsWord reports whether char ends the word it's in. A newline is read separately, so
// that the line it ends can start a heredoc's body.
func endsWord(char byte) bool {
	return isSpace(char) || char == '\n' || isOperator(char)
}

func isOperator(char byte) bool {
	return strings.IndexByte("&|;()<>", char) >= 0
}
