package skills

import "strings"

// parseFrontMatter reads the top-level `key: value` pairs between the leading `---`
// lines. It handles quoted values and `|` or `>` blocks, which is all a SKILL.md's name
// and description use. ok is false if the file has no front matter.
func parseFrontMatter(text string) (fields map[string]string, body string, ok bool) {
	text = strings.TrimPrefix(text, "\uFEFF")
	lines := strings.Split(strings.ReplaceAll(text, "\r\n", "\n"), "\n")
	if len(lines) == 0 || strings.TrimSpace(lines[0]) != "---" {
		return nil, text, false
	}
	end := -1
	for i := 1; i < len(lines); i++ {
		if strings.TrimSpace(lines[i]) == "---" {
			end = i
			break
		}
	}
	if end < 0 {
		return nil, text, false
	}
	fields = map[string]string{}
	for i := 1; i < end; i++ {
		line := lines[i]
		if line == "" || line[0] == ' ' || line[0] == '\t' || line[0] == '#' {
			continue
		}
		key, value, found := strings.Cut(line, ":")
		if !found {
			continue
		}
		key = strings.TrimSpace(key)
		value = strings.TrimSpace(value)
		if strings.HasPrefix(value, "|") || strings.HasPrefix(value, ">") {
			var block []string
			for i+1 < end && (lines[i+1] == "" || lines[i+1][0] == ' ' || lines[i+1][0] == '\t') {
				i++
				block = append(block, strings.TrimSpace(lines[i]))
			}
			separator := " "
			if value[0] == '|' {
				separator = "\n"
			}
			fields[key] = strings.TrimSpace(strings.Join(block, separator))
			continue
		}
		fields[key] = unquote(value)
	}
	return fields, strings.Join(lines[end+1:], "\n"), true
}

func unquote(value string) string {
	if len(value) >= 2 {
		first, last := value[0], value[len(value)-1]
		if first == '"' && last == '"' {
			return strings.ReplaceAll(value[1:len(value)-1], `\"`, `"`)
		}
		if first == '\'' && last == '\'' {
			return strings.ReplaceAll(value[1:len(value)-1], "''", "'")
		}
	}
	return value
}
