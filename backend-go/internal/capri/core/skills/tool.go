package skills

import (
	"fmt"
	"strings"

	"github.com/danangrahma/capri-backend-go/internal/capri/core"
)

// SkillTool is the agent's tool for reading enabled skills.
type SkillTool struct {
	Skills   []Skill
	MaxChars int
}

func (t *SkillTool) Definition() core.Tool {
	return core.Tool{
		Type: "function",
		Function: core.ToolFunction{
			Name:        "use_skill",
			Description: "Get a skill's instructions. Long ones have several parts: get all of them before you start.",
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

func (t *SkillTool) Run(name string, part int) string {
	byName := map[string]Skill{}
	names := make([]string, 0, len(t.Skills))
	for _, skill := range t.Skills {
		byName[skill.Name] = skill
		names = append(names, skill.Name)
	}
	skill, ok := byName[name]
	if !ok {
		return fmt.Sprintf("Error: there's no skill called %s. Skills: %s", name, strings.Join(names, ", "))
	}
	content := skill.Content
	var parts []string
	for i := 0; i < len(content); i += t.MaxChars {
		end := i + t.MaxChars
		if end > len(content) {
			end = len(content)
		}
		parts = append(parts, content[i:end])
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
