package skills

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestParseFrontMatter(t *testing.T) {
	fields, body, ok := parseFrontMatter("\uFEFF---\r\nname: \"my skill\"\r\ndescription: >\r\n  Folded\r\n  over lines\r\nother: 'it''s'\r\n---\r\n# Body")
	if !ok || fields["name"] != "my skill" || fields["description"] != "Folded over lines" || fields["other"] != "it's" || body != "# Body" {
		t.Fatalf("fields = %q, body = %q, ok = %v", fields, body, ok)
	}
	if _, _, ok := parseFrontMatter("# No front matter"); ok {
		t.Fatal("a file without front matter was parsed")
	}
	if _, _, ok := parseFrontMatter("---\nname: unclosed"); ok {
		t.Fatal("unclosed front matter was parsed")
	}
}

func newTestService(t *testing.T) *SkillService {
	t.Helper()
	store, err := NewSkillStore(filepath.Join(t.TempDir(), "skills.db"))
	if err != nil {
		t.Fatal(err)
	}
	return NewSkillService(store)
}

func TestAddFolderIndexesItsSkills(t *testing.T) {
	folder := t.TempDir()
	writeSkill(t, filepath.Join(folder, "review"), "name: review-code\ndescription: Review a change", "# Review")
	// Named after its folder
	writeSkill(t, filepath.Join(folder, "nested", "Release Notes"), "description: Write release notes", "# Notes")
	writeSkill(t, filepath.Join(folder, "broken"), "name: broken", "No description")
	writeSkill(t, filepath.Join(folder, "copy"), "name: review-code\ndescription: Another", "# Copy")
	writeSkill(t, filepath.Join(folder, "node_modules", "dep"), "name: dep\ndescription: Skipped", "")
	writeSkill(t, filepath.Join(folder, ".hidden"), "name: hidden\ndescription: Skipped", "")

	service := newTestService(t)
	result, err := service.AddFolder(folder)
	if err != nil {
		t.Fatal(err)
	}
	if result.Folder.SkillCount != 2 || len(result.Problems) != 2 {
		t.Fatalf("result = %+v", result)
	}
	list, _ := service.ListSkills()
	if len(list) != 2 || list[0].Name != "release-notes" || list[1].Name != "review-code" || list[1].Folder != folder {
		t.Fatalf("skills = %+v", list)
	}
	if list[1].Location != filepath.Join(folder, "copy", SkillFileName) && list[1].Location != filepath.Join(folder, "review", SkillFileName) {
		t.Fatalf("location = %s", list[1].Location)
	}

	if _, err := service.AddFolder("relative/path"); err == nil {
		t.Fatal("a relative path was added")
	}
	if _, err := service.AddFolder(filepath.Join(folder, "missing")); err == nil {
		t.Fatal("a missing folder was added")
	}
}

func TestTheFirstFolderKeepsASharedName(t *testing.T) {
	first, second := t.TempDir(), t.TempDir()
	writeSkill(t, first, "name: shared\ndescription: First", "")
	writeSkill(t, second, "name: shared\ndescription: Second", "")
	service := newTestService(t)
	if _, err := service.AddFolder(first); err != nil {
		t.Fatal(err)
	}
	result, err := service.AddFolder(second)
	if err != nil {
		t.Fatal(err)
	}
	if result.Folder.SkillCount != 0 || len(result.Problems) != 1 || !strings.Contains(result.Problems[0], "already the name") {
		t.Fatalf("second = %+v", result)
	}
	results, err := service.Rescan()
	if err != nil || len(results) != 2 || results[0].Folder.SkillCount != 1 {
		t.Fatalf("rescan = %+v, %v", results, err)
	}
	list, _ := service.ListSkills()
	if len(list) != 1 || list[0].Description != "First" {
		t.Fatalf("skills = %+v", list)
	}
}

func TestRescanAndRemove(t *testing.T) {
	folder := t.TempDir()
	service := newTestService(t)
	if _, err := service.AddFolder(folder); err != nil {
		t.Fatal(err)
	}
	writeSkill(t, filepath.Join(folder, "new"), "name: new-one\ndescription: Added later", "")
	if results, err := service.Rescan(); err != nil || results[0].Folder.SkillCount != 1 {
		t.Fatalf("rescan = %+v, %v", results, err)
	}

	// A folder that's gone keeps its place, with no skills
	if err := os.RemoveAll(folder); err != nil {
		t.Fatal(err)
	}
	results, err := service.Rescan()
	if err != nil || results[0].Folder.SkillCount != 0 || len(results[0].Problems) != 1 {
		t.Fatalf("rescan of a gone folder = %+v, %v", results, err)
	}

	if err := service.RemoveFolder(folder); err != nil {
		t.Fatal(err)
	}
	if folders, _ := service.ListFolders(); len(folders) != 0 {
		t.Fatalf("folders = %+v", folders)
	}
	if _, ok := service.RemoveFolder(folder).(*FolderNotFoundError); !ok {
		t.Fatal("removing it twice didn't say it's not found")
	}
}
