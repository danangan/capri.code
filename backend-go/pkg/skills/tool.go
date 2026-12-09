package skills

import (
	"fmt"
	"strings"

	"github.com/danangrahma/capri-backend-go/pkg/llm"
)

// MaxMatches is how many skills find_skills names at once, so a broad search can't fill
// the context window.
const MaxMatches = 50

// FindSkillsTool is the agent's tool for searching the skills the user enabled, by name
// and description. The system prompt doesn't list them, so this is how it finds one.
type FindSkillsTool struct {
	Skills []Skill
}

func (t *FindSkillsTool) Definition() llm.Tool {
	return llm.Tool{
		Type: "function",
		Function: llm.ToolFunction{
			Name:        "find_skills",
			Description: "Search the user's saved skills, which are instructions for certain kinds of work, by their names and descriptions. Search before you start, and get a fitting one with load_skill before you follow it. An empty query lists them all.",
			Parameters: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"query": map[string]any{"type": "string", "description": "The words to look for, such as 'review' or 'release notes'"},
				},
			},
		},
	}
}

// Run returns each skill that matches every word of query, in its name or description,
// and says so when none do. An empty query matches all of them.
func (t *FindSkillsTool) Run(query string) string {
	words := strings.Fields(strings.ToLower(query))
	lines := make([]string, 0, len(t.Skills))
	for _, skill := range t.Skills {
		if !matchesWords(strings.ToLower(skill.Name+"\n"+skill.Description), words) {
			continue
		}
		lines = append(lines, "- "+skill.Name+": "+skill.Description)
	}
	if len(lines) == 0 {
		return fmt.Sprintf("No skills match %q. Try a different word, or go on without a skill.", query)
	}
	more := ""
	if len(lines) > MaxMatches {
		more = fmt.Sprintf("\n\nThere are %d more. Search for a narrower word to see the rest.", len(lines)-MaxMatches)
		lines = lines[:MaxMatches]
	}
	return strings.Join(lines, "\n") + more
}

func matchesWords(haystack string, words []string) bool {
	for _, word := range words {
		if !strings.Contains(haystack, word) {
			return false
		}
	}
	return true
}

// LoadSkillTool is the agent's tool for reading one of the enabled skills' instructions.
type LoadSkillTool struct {
	Skills   []Skill
	MaxChars int
}

func (t *LoadSkillTool) Definition() llm.Tool {
	return llm.Tool{
		Type: "function",
		Function: llm.ToolFunction{
			Name:        "load_skill",
			Description: "Get one of the user's skills, from find_skills, as its instructions. Long ones have several parts: get all of them before you start.",
			Parameters: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"name": map[string]any{"type": "string", "description": "The skill's name"},
					"part": map[string]any{"type": "integer", "description": "Which part, starting at 1", "default": 1},
				},
				"required": []string{"name"},
			},
		},
	}
}

func (t *LoadSkillTool) Run(name string, part int) string {
	byName := map[string]Skill{}
	names := make([]string, 0, len(t.Skills))
	for _, skill := range t.Skills {
		byName[skill.Name] = skill
		names = append(names, skill.Name)
	}
	skill, ok := byName[name]
	if !ok {
		return fmt.Sprintf("Error: there's no skill called %s. Use find_skills to look for one. Skills: %s", name, strings.Join(names, ", "))
	}
	maxChars := t.MaxChars
	if maxChars <= 0 {
		// A model with no context window set still gets one part, not no reply
		maxChars = len(skill.Content) + 1
	}
	var parts []string
	for i := 0; i < len(skill.Content); i += maxChars {
		end := i + maxChars
		if end > len(skill.Content) {
			end = len(skill.Content)
		}
		parts = append(parts, skill.Content[i:end])
	}
	if part < 1 || part > len(parts) {
		return fmt.Sprintf("Error: %s has parts 1 to %d", name, len(parts))
	}
	label := ""
	if len(parts) > 1 {
		label = fmt.Sprintf(" (part %d of %d)", part, len(parts))
	}
	return fmt.Sprintf("Skill: %s%s\n\n%s", name, label, parts[part-1])
}
