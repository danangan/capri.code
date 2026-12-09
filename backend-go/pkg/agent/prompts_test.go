package agent

import (
	"strings"
	"testing"

	"github.com/danangrahma/capri-backend-go/pkg/skills"
)

func testSkillList() []skills.Skill {
	return []skills.Skill{{SkillDraft: skills.SkillDraft{
		Name: "review-code",
		SkillUpdate: skills.SkillUpdate{
			SkillContent: skills.SkillContent{Description: "Use it for review-code"},
		},
	}}}
}

// The agent searches for a skill itself, so the prompt says the tools exist, and doesn't
// list every skill's description.
func TestJoinPromptsDoesntListSkills(t *testing.T) {
	got := JoinPrompts(nil, "", nil, testSkillList())
	if strings.Contains(got, "review-code") {
		t.Fatalf("the prompt names a skill:\n%s", got)
	}
	for _, want := range []string{"find_skills", "load_skill"} {
		if !strings.Contains(got, want) {
			t.Fatalf("the prompt doesn't mention %s:\n%s", want, got)
		}
	}
}

func TestJoinPromptsLeavesOutSkillsWithoutAny(t *testing.T) {
	if got := JoinPrompts(nil, "", nil, nil); strings.Contains(got, "find_skills") {
		t.Fatalf("the prompt mentions skills when there are none:\n%s", got)
	}
}
