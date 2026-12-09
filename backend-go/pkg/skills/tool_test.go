package skills

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func writeSkill(t *testing.T, dir, frontMatter, body string) string {
	t.Helper()
	if err := os.MkdirAll(dir, 0o700); err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(dir, SkillFileName)
	if err := os.WriteFile(path, []byte("---\n"+frontMatter+"\n---\n"+body), 0o600); err != nil {
		t.Fatal(err)
	}
	return path
}

func testSkills(t *testing.T) []Skill {
	dir := t.TempDir()
	return []Skill{
		{Name: "review-code", Description: "Use it to review a change",
			Location: writeSkill(t, filepath.Join(dir, "review"), "name: review-code", "# Review\n\nLook closely.")},
		{Name: "release-notes", Description: "Write the notes for a release",
			Location: writeSkill(t, filepath.Join(dir, "notes"), "name: release-notes", "# Notes\n\nBe brief.")},
	}
}

func listedNames(text string) string {
	names := []string{}
	for _, line := range strings.Split(text, "\n") {
		if rest, ok := strings.CutPrefix(line, "- "); ok {
			name, _, _ := strings.Cut(rest, ":")
			names = append(names, name)
		}
	}
	return strings.Join(names, ",")
}

func TestFindSkillsMatchesNameAndDescription(t *testing.T) {
	tools := &SkillTools{Skills: testSkills(t)}
	cases := map[string]string{
		"review":         "review-code",
		"a \"'":          "",
		"RELEASE":        "release-notes",
		"notes":          "release-notes",
		"":               "review-code,release-notes",
		"it":             "review-code,release-notes",
		"review release": "",
		"code change":    "review-code",
	}
	for search, want := range cases {
		got := tools.Find(search)
		if listedNames(got) != want {
			t.Errorf("%q matched %v, want %v: %s", search, listedNames(got), want, got)
		}
		if want == "" && !strings.Contains(got, "No skills match") {
			t.Errorf("%q doesn't say nothing matched: %s", search, got)
		}
	}
}

func TestListAllSkills(t *testing.T) {
	if got := listedNames((&SkillTools{Skills: testSkills(t)}).ListAll()); got != "review-code,release-notes" {
		t.Fatalf("list_all_skills = %s", got)
	}
	if got := (&SkillTools{}).ListAll(); !strings.Contains(got, "no skills") {
		t.Fatalf("no skills = %q", got)
	}
}

func TestListsAreLimited(t *testing.T) {
	list := make([]Skill, 0, MaxMatches+2)
	for i := 0; i < MaxMatches+2; i++ {
		list = append(list, Skill{Name: "skill-" + strings.Repeat("x", i+1), Description: "Same description"})
	}
	tools := &SkillTools{Skills: list}
	for _, got := range []string{tools.Find("same"), tools.ListAll()} {
		if lines := strings.Count(got, "\n- ") + 1; lines != MaxMatches {
			t.Fatalf("%d skills were listed, want %d", lines, MaxMatches)
		}
		if !strings.Contains(got, "2 more") {
			t.Fatalf("the rest aren't mentioned: %s", got)
		}
	}
}

func TestLoadSkillsReadsTheFileWithoutItsFrontMatter(t *testing.T) {
	list := testSkills(t)
	tools := &SkillTools{Skills: list, MaxChars: 1000}
	got := tools.Load("review-code", "", 1)
	if !strings.Contains(got, "Skill: review-code") || !strings.Contains(got, "Look closely.") || strings.Contains(got, "name:") {
		t.Fatalf("load_skills = %q", got)
	}
	if got := tools.Load("missing", "", 1); !strings.Contains(got, "there's no skill called missing") {
		t.Fatalf("a missing skill = %q", got)
	}
	// It reads the file when called, so an edit shows without indexing again
	writeSkill(t, filepath.Dir(list[0].Location), "name: review-code", "Changed.")
	if got := tools.Load("review-code", "", 1); !strings.Contains(got, "Changed.") {
		t.Fatalf("after an edit = %q", got)
	}
	os.Remove(list[0].Location)
	if got := tools.Load("review-code", "", 1); !strings.Contains(got, "no longer exists") {
		t.Fatalf("a deleted file = %q", got)
	}
}

func TestLoadSkillsReturnsEveryPart(t *testing.T) {
	content := strings.Repeat("aé", 10)
	location := writeSkill(t, t.TempDir(), "name: long", content)
	tools := &SkillTools{Skills: []Skill{{Name: "long", Location: location}}, MaxChars: 4}
	var parts []string
	for part := 1; part <= 5; part++ {
		got := tools.Load("long", "", part)
		parts = append(parts, strings.SplitN(got, "\n\n", 2)[1])
		if !strings.Contains(got, "part ") {
			t.Fatalf("part %d isn't labelled: %q", part, got)
		}
	}
	if strings.Join(parts, "") != content {
		t.Fatalf("parts = %q, want %q", strings.Join(parts, ""), content)
	}
	for _, part := range []int{0, 6} {
		if got := tools.Load("long", "", part); !strings.Contains(got, "parts 1 to 5") {
			t.Fatalf("part %d = %q", part, got)
		}
	}
	// A model with no context window set still gets the whole skill
	if got := (&SkillTools{Skills: []Skill{{Name: "long", Location: location}}}).Load("long", "", 1); !strings.Contains(got, content) {
		t.Fatalf("without a context window = %q", got)
	}
}

func writeFile(t *testing.T, path, content string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(content), 0o600); err != nil {
		t.Fatal(err)
	}
}

func TestLoadSkillsListsAndReadsItsOtherFiles(t *testing.T) {
	root := t.TempDir()
	dir := filepath.Join(root, "review")
	location := writeSkill(t, dir, "name: review-code", "Read references/checklist.md first.")
	writeFile(t, filepath.Join(dir, "references", "checklist.md"), "- Tests pass")
	writeFile(t, filepath.Join(dir, "scripts", "lint.sh"), "#!/bin/sh\necho lint")
	writeFile(t, filepath.Join(dir, "logo.png"), "\x89PNG\x00\x01")
	writeFile(t, filepath.Join(dir, ".git", "config"), "secret")
	writeFile(t, filepath.Join(dir, "node_modules", "dep", "index.js"), "")
	// A nested skill is a skill of its own, not one of this one's files
	writeSkill(t, filepath.Join(dir, "nested"), "name: nested\ndescription: Nested", "")
	writeFile(t, filepath.Join(root, "outside.md"), "Outside")
	if err := os.Symlink(filepath.Join(root, "outside.md"), filepath.Join(dir, "link.md")); err != nil {
		t.Fatal(err)
	}
	tools := &SkillTools{Skills: []Skill{{Name: "review-code", Location: location}}, MaxChars: 1000}

	got := tools.Load("review-code", "", 1)
	for _, want := range []string{"Read references/checklist.md first.", "- references/checklist.md (12 B)", "- scripts/lint.sh", "- logo.png"} {
		if !strings.Contains(got, want) {
			t.Fatalf("instructions are missing %q:\n%s", want, got)
		}
	}
	for _, unwanted := range []string{".git", "node_modules", "nested", "SKILL.md ("} {
		if strings.Contains(got, unwanted) {
			t.Fatalf("instructions list %q:\n%s", unwanted, got)
		}
	}

	if got := tools.Load("review-code", "references/checklist.md", 1); !strings.Contains(got, "file references/checklist.md") || !strings.Contains(got, "- Tests pass") || strings.Contains(got, "Other files") {
		t.Fatalf("a file = %q", got)
	}
	for file, want := range map[string]string{
		"../outside.md":               "inside the skill's folder",
		"/etc/hosts":                  "inside the skill's folder",
		"link.md":                     "outside the skill's folder",
		".git/config":                 "hidden",
		"logo.png":                    "isn't a text file",
		"missing.md":                  "doesn't exist",
		"references":                  "isn't a file",
		"references/../../outside.md": "inside the skill's folder",
	} {
		if got := tools.Load("review-code", file, 1); !strings.Contains(got, want) || strings.Contains(got, "Outside") || strings.Contains(got, "secret") {
			t.Errorf("%s = %q, want %q", file, got, want)
		}
	}
}
