package skills

import (
	"strings"
	"testing"
)

func testSkills() []Skill {
	return []Skill{
		{SkillDraft: SkillDraft{Name: "review-code", SkillUpdate: SkillUpdate{
			SkillContent: SkillContent{Description: "Use it to review a change", Content: "# Review\n\nLook closely."},
		}}, Enabled: true},
		{SkillDraft: SkillDraft{Name: "release-notes", SkillUpdate: SkillUpdate{
			SkillContent: SkillContent{Description: "Write the notes for a release", Content: "# Notes\n\nBe brief."},
		}}, Enabled: true},
	}
}

func TestFindSkillsMatchesNameAndDescription(t *testing.T) {
	tool := &FindSkillsTool{Skills: testSkills()}
	cases := map[string][]string{
		"review":         {"review-code"},
		"a \"'":          nil,
		"RELEASE":        {"release-notes"},
		"notes":          {"release-notes"},
		"":               {"review-code", "release-notes"},
		"it":             {"review-code", "release-notes"},
		"review release": nil,
		"code change":    {"review-code"},
	}
	for query, want := range cases {
		got := tool.Run(query)
		names := []string{}
		for _, line := range strings.Split(got, "\n") {
			if rest, ok := strings.CutPrefix(line, "- "); ok {
				name, _, _ := strings.Cut(rest, ":")
				names = append(names, name)
			}
		}
		if strings.Join(names, ",") != strings.Join(want, ",") {
			t.Errorf("%q matched %v, want %v: %s", query, names, want, got)
		}
	}
}

func TestFindSkillsSaysWhenNothingMatches(t *testing.T) {
	tool := &FindSkillsTool{Skills: testSkills()}
	got := tool.Run("deploy")
	if !strings.Contains(got, "No skills match") || strings.Contains(got, "review-code") {
		t.Fatalf("no match = %q", got)
	}
}

func TestFindSkillsLimitsTheList(t *testing.T) {
	skills := make([]Skill, 0, MaxMatches+2)
	for i := 0; i < MaxMatches+2; i++ {
		skills = append(skills, Skill{SkillDraft: SkillDraft{
			Name:        "skill-" + strings.Repeat("x", i+1),
			SkillUpdate: SkillUpdate{SkillContent: SkillContent{Description: "Same description"}},
		}})
	}
	got := (&FindSkillsTool{Skills: skills}).Run("same")
	if lines := strings.Count(got, "\n- ") + 1; lines != MaxMatches {
		t.Fatalf("%d skills were listed, want %d", lines, MaxMatches)
	}
	if !strings.Contains(got, "2 more") {
		t.Fatalf("the rest aren't mentioned: %s", got)
	}
}

func TestLoadSkillReturnsItsInstructions(t *testing.T) {
	tool := &LoadSkillTool{Skills: testSkills(), MaxChars: 1000}
	got := tool.Run("review-code", 1)
	if !strings.Contains(got, "Skill: review-code") || !strings.Contains(got, "Look closely.") {
		t.Fatalf("load_skill = %q", got)
	}
	if got := tool.Run("missing", 1); !strings.Contains(got, "there's no skill called missing") {
		t.Fatalf("a missing skill = %q", got)
	}
}

func TestLoadSkillReturnsEveryPart(t *testing.T) {
	content := strings.Repeat("ab", 10)
	tool := &LoadSkillTool{
		Skills:   []Skill{{SkillDraft: SkillDraft{Name: "long", SkillUpdate: SkillUpdate{SkillContent: SkillContent{Content: content}}}}},
		MaxChars: 4,
	}
	var parts []string
	for part := 1; part <= 5; part++ {
		got := tool.Run("long", part)
		parts = append(parts, strings.SplitN(got, "\n\n", 2)[1])
		if !strings.Contains(got, "part ") {
			t.Fatalf("part %d isn't labelled: %q", part, got)
		}
	}
	if strings.Join(parts, "") != content {
		t.Fatalf("parts = %q, want %q", strings.Join(parts, ""), content)
	}
	if got := tool.Run("long", 6); !strings.Contains(got, "parts 1 to 5") {
		t.Fatalf("a part past the end = %q", got)
	}
	if got := tool.Run("long", 0); !strings.Contains(got, "parts 1 to 5") {
		t.Fatalf("part 0 = %q", got)
	}
}

// A model with no context window set still gets the whole skill.
func TestLoadSkillWithoutAContextWindow(t *testing.T) {
	tool := &LoadSkillTool{Skills: testSkills()}
	if got := tool.Run("review-code", 1); !strings.Contains(got, "Look closely.") {
		t.Fatalf("load_skill = %q", got)
	}
}
