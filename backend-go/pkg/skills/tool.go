package skills

import (
	"fmt"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/llm"
)

const (
	// MaxMatches is how many skills list_all_skills and find_skills name at once, so a
	// big folder can't fill the context window.
	MaxMatches = 50
	// The largest SKILL.md load_skills reads
	maxSkillBytes = 1 << 20
)

// SkillTools are the agent's tools for the skills indexed when the agent was made:
// list_all_skills, find_skills and load_skills. The system prompt doesn't list them, so
// these are how it finds one. load_skills reads the file, so edits show without a rescan.
type SkillTools struct {
	Skills []Skill
	// The most of a skill's instructions one load_skills call returns
	MaxChars int
}

func (t *SkillTools) ListDefinition() llm.Tool {
	return llm.Tool{
		Type: "function",
		Function: llm.ToolFunction{
			Name:        "list_all_skills",
			Description: "List the user's skills, which are instructions for certain kinds of work, with their descriptions. Use find_skills instead when you know what kind of work you need one for.",
			Parameters:  map[string]any{"type": "object", "properties": map[string]any{}},
		},
	}
}

func (t *SkillTools) FindDefinition() llm.Tool {
	return llm.Tool{
		Type: "function",
		Function: llm.ToolFunction{
			Name:        "find_skills",
			Description: "Search the user's skills by their names and descriptions. Search before you start, and get a fitting one with load_skills before you follow it.",
			Parameters: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"search": map[string]any{"type": "string", "description": "The words to look for, such as 'review' or 'release notes'. A skill matches if it has all of them"},
				},
				"required": []string{"search"},
			},
		},
	}
}

func (t *SkillTools) LoadDefinition() llm.Tool {
	return llm.Tool{
		Type: "function",
		Function: llm.ToolFunction{
			Name:        "load_skills",
			Description: "Get one of the user's skills, from list_all_skills or find_skills, as its instructions, with a list of the other files in its folder. Long ones have several parts: get all of them before you start. To read one of its other files, such as a reference the instructions mention, give its path as file. These files are on the user's computer, not in your sandbox, so you can read them but not run them.",
			Parameters: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"skill_name": map[string]any{"type": "string", "description": "The skill's name"},
					"file":       map[string]any{"type": "string", "description": "One of the skill's other files, by the path load_skills listed. Leave it out for the instructions"},
					"part":       map[string]any{"type": "integer", "description": "Which part, starting at 1", "default": 1},
				},
				"required": []string{"skill_name"},
			},
		},
	}
}

func (t *SkillTools) ListAll() string {
	if len(t.Skills) == 0 {
		return "The user has no skills."
	}
	return t.describe(t.Skills, "")
}

// Find returns each skill that has every word of search in its name or description.
func (t *SkillTools) Find(search string) string {
	words := strings.Fields(strings.ToLower(search))
	var matches []Skill
	for _, skill := range t.Skills {
		if matchesWords(strings.ToLower(skill.Name+"\n"+skill.Description), words) {
			matches = append(matches, skill)
		}
	}
	if len(matches) == 0 {
		return fmt.Sprintf("No skills match %q. Try a different word, list them all with list_all_skills, or go on without a skill.", search)
	}
	return t.describe(matches, "Search for a narrower word to see the rest.")
}

func (t *SkillTools) describe(list []Skill, narrower string) string {
	lines := make([]string, 0, min(len(list), MaxMatches))
	for _, skill := range list[:min(len(list), MaxMatches)] {
		lines = append(lines, "- "+skill.Name+": "+skill.Description)
	}
	text := strings.Join(lines, "\n")
	if more := len(list) - MaxMatches; more > 0 {
		if narrower == "" {
			narrower = "Use find_skills to see the rest."
		}
		text += fmt.Sprintf("\n\nThere are %d more. %s", more, narrower)
	}
	return text
}

func matchesWords(haystack string, words []string) bool {
	for _, word := range words {
		if !strings.Contains(haystack, word) {
			return false
		}
	}
	return true
}

// Load returns a skill's instructions, or one of the other files in its folder. The
// instructions' last part lists the other files.
func (t *SkillTools) Load(name, file string, part int) string {
	var skill *Skill
	names := make([]string, 0, len(t.Skills))
	for i := range t.Skills {
		names = append(names, t.Skills[i].Name)
		if t.Skills[i].Name == name {
			skill = &t.Skills[i]
		}
	}
	if skill == nil {
		return fmt.Sprintf("Error: there's no skill called %s. Skills: %s", name, strings.Join(names, ", "))
	}
	var content, files string
	var err error
	if file == "" {
		content, err = readInstructions(skill.Location, maxSkillBytes)
		files = describeSkillFiles(skill.Location)
	} else {
		content, err = readSkillFile(skill.Location, file)
	}
	if err != nil {
		return fmt.Sprintf("Error: %s can't be read: %v", name, err)
	}
	maxChars := t.MaxChars
	if maxChars <= 0 {
		// A model with no context window set still gets one part, not no reply
		maxChars = len(content) + 1
	}
	parts := splitParts(content, maxChars)
	if part < 1 || part > len(parts) {
		return fmt.Sprintf("Error: %s has parts 1 to %d", name, len(parts))
	}
	label := ""
	if len(parts) > 1 {
		label = fmt.Sprintf(" (part %d of %d)", part, len(parts))
	}
	header := fmt.Sprintf("Skill: %s%s", name, label)
	if file != "" {
		header = fmt.Sprintf("Skill: %s, file %s%s", name, file, label)
	}
	text := header + "\n\n" + parts[part-1]
	if files != "" && part == len(parts) {
		text += "\n\n---\n" + files
	}
	return text
}

// splitParts cuts on rune boundaries, so a part is valid UTF-8.
func splitParts(content string, maxChars int) []string {
	runes := []rune(content)
	if len(runes) == 0 {
		return []string{""}
	}
	var parts []string
	for i := 0; i < len(runes); i += maxChars {
		parts = append(parts, string(runes[i:min(i+maxChars, len(runes))]))
	}
	return parts
}
