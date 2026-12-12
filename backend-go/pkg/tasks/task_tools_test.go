package tasks

import (
	"context"
	"encoding/json"
	"path/filepath"
	"strings"
	"testing"
)

func newTaskToolsFixture(t *testing.T) (*TaskTools, *TaskService) {
	t.Helper()
	path := filepath.Join(t.TempDir(), "tasks.db")
	taskStore, err := NewTaskStore(path)
	if err != nil {
		t.Fatal(err)
	}
	runStore, err := NewRunStore(path)
	if err != nil {
		t.Fatal(err)
	}
	service := NewTaskService(taskStore, runStore)
	return &TaskTools{TaskService: service}, service
}

func createFields() TaskFields {
	return TaskFields{Instruction: "Bump the dependencies", Model: "gpt-5", Repos: []string{"owner/repo"}}
}

func TestCreateTaskToolSavesAValidatedTask(t *testing.T) {
	class, service := newTaskToolsFixture(t)
	fields := createFields()
	fields.Title = ptr("Dependencies")
	created, err := class.Create(context.Background(), fields)
	if err != nil {
		t.Fatal(err)
	}
	var result struct {
		ID    string  `json:"id"`
		Title *string `json:"title"`
	}
	if err := json.Unmarshal([]byte(created), &result); err != nil {
		t.Fatal(err)
	}
	if result.Title == nil || *result.Title != "Dependencies" {
		t.Fatalf("title = %v, want Dependencies", result.Title)
	}
	task, err := service.GetTask(context.Background(), result.ID)
	if err != nil {
		t.Fatal(err)
	}
	if task.Instruction != "Bump the dependencies" || len(task.Repos) != 1 || task.Repos[0] != "owner/repo" {
		t.Fatalf("task = %+v", task)
	}
	if task.Model == nil || *task.Model != "gpt-5" || task.TimeoutMinutes != DefaultTimeoutMinutes {
		t.Fatalf("model or timeout = %+v", task)
	}
}

func TestCreateTaskToolRefusesWhatTheAPIRefuses(t *testing.T) {
	class, service := newTaskToolsFixture(t)
	cases := []struct {
		name    string
		change  func(*TaskFields)
		message string
	}{
		{"empty instruction", func(f *TaskFields) { f.Instruction = "  " }, "instruction must not be empty"},
		{"empty model", func(f *TaskFields) { f.Model = "" }, "model must not be empty"},
		{"long title", func(f *TaskFields) { f.Title = ptr(strings.Repeat("a", 81)) }, "title must be between 1 and 80 characters"},
		{"empty title", func(f *TaskFields) { f.Title = ptr(" ") }, "title must be between 1 and 80 characters"},
		{"repo without an owner", func(f *TaskFields) { f.Repos = []string{"repo"} }, "repo must be owner/name"},
		{"empty system prompt", func(f *TaskFields) { f.SystemPrompt = ptr(" ") }, "system_prompt must be between 1 and 20000 characters"},
		{"timeout too short", func(f *TaskFields) { f.TimeoutMinutes = intPtr(0) }, "timeout_minutes must be between 1 and 720"},
		{"timeout too long", func(f *TaskFields) { f.TimeoutMinutes = intPtr(MaxTimeoutMinutes + 1) }, "timeout_minutes must be between 1 and 720"},
		{"unknown time zone", func(f *TaskFields) { f.Schedule = ptr("0 9 * * 1"); f.Timezone = ptr("Mars/Olympus") }, "timezone must be a known time zone"},
		{"invalid cron", func(f *TaskFields) { f.Schedule = ptr("every monday") }, "5-field cron schedule"},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			fields := createFields()
			testCase.change(&fields)
			_, err := class.Create(context.Background(), fields)
			if err == nil || !strings.Contains(err.Error(), testCase.message) {
				t.Fatalf("err = %v, want %q", err, testCase.message)
			}
		})
	}
	page, err := service.ListTasks(context.Background(), 10, 0, "", nil, nil, nil)
	if err != nil {
		t.Fatal(err)
	}
	if page.Total != 0 {
		t.Fatalf("a refused create saved %d tasks", page.Total)
	}
}

func TestCreateTaskToolMakesAScheduledTask(t *testing.T) {
	class, service := newTaskToolsFixture(t)
	fields := createFields()
	fields.Schedule = ptr("0 9 * * 1")
	fields.Timezone = ptr("Europe/Berlin")
	created, err := class.Create(context.Background(), fields)
	if err != nil {
		t.Fatal(err)
	}
	var result struct{ ID string }
	if err := json.Unmarshal([]byte(created), &result); err != nil {
		t.Fatal(err)
	}
	task, err := service.GetTask(context.Background(), result.ID)
	if err != nil {
		t.Fatal(err)
	}
	if task.Schedule == nil || *task.Schedule != "0 9 * * 1" {
		t.Fatalf("schedule = %v", task.Schedule)
	}
	if task.Timezone == nil || *task.Timezone != "Europe/Berlin" {
		t.Fatalf("timezone = %v", task.Timezone)
	}
	if task.Status != TaskScheduled {
		t.Fatalf("status = %v", task.Status)
	}
}

func TestEditTaskToolChangesOnlyTheFieldsItSets(t *testing.T) {
	class, service := newTaskToolsFixture(t)
	fields := createFields()
	fields.Title = ptr("Before")
	fields.SystemPrompt = ptr("Be terse")
	fields.TimeoutMinutes = intPtr(30)
	created, err := class.Create(context.Background(), fields)
	if err != nil {
		t.Fatal(err)
	}
	var made struct{ ID string }
	if err := json.Unmarshal([]byte(created), &made); err != nil {
		t.Fatal(err)
	}

	instruction := "Bump the major dependencies"
	updated, err := class.Edit(context.Background(), made.ID, TaskChange{Instruction: &instruction})
	if err != nil {
		t.Fatal(err)
	}
	var result TaskDTO
	if err := json.Unmarshal([]byte(updated), &result); err != nil {
		t.Fatal(err)
	}
	if result.Instruction != instruction {
		t.Fatalf("instruction = %q", result.Instruction)
	}
	if result.Title == nil || *result.Title != "Before" || result.SystemPrompt == nil || *result.SystemPrompt != "Be terse" {
		t.Fatalf("an edit to the instruction changed the rest: %+v", result)
	}
	if result.TimeoutMinutes != 30 {
		t.Fatalf("timeout_minutes = %d, want 30", result.TimeoutMinutes)
	}
	if result.Model == nil || *result.Model != "gpt-5" || len(result.Repos) != 1 {
		t.Fatalf("model or repos changed: %+v", result)
	}
	saved, err := service.GetTask(context.Background(), made.ID)
	if err != nil {
		t.Fatal(err)
	}
	if saved.Instruction != instruction || saved.Title == nil || *saved.Title != "Before" {
		t.Fatalf("saved = %+v", saved)
	}
}

func TestEditTaskToolRefusesAnInvalidFieldAndKeepsTheTask(t *testing.T) {
	class, service := newTaskToolsFixture(t)
	created, err := class.Create(context.Background(), createFields())
	if err != nil {
		t.Fatal(err)
	}
	var made struct{ ID string }
	if err := json.Unmarshal([]byte(created), &made); err != nil {
		t.Fatal(err)
	}
	empty := ""
	invalidCron := "sometimes"
	for _, change := range []TaskChange{{Model: &empty}, {Schedule: &invalidCron}} {
		if _, err := class.Edit(context.Background(), made.ID, change); err == nil {
			t.Fatal("an invalid edit was accepted")
		}
	}
	task, err := service.GetTask(context.Background(), made.ID)
	if err != nil {
		t.Fatal(err)
	}
	if task.Model == nil || *task.Model != "gpt-5" || task.Schedule != nil || task.Instruction != "Bump the dependencies" {
		t.Fatalf("a refused edit changed the task: %+v", task)
	}
}

func TestEditTaskToolRefusesAnUnknownTask(t *testing.T) {
	class, _ := newTaskToolsFixture(t)
	instruction := "anything"
	_, err := class.Edit(context.Background(), "not-a-task", TaskChange{Instruction: &instruction})
	var notFound *TaskNotFoundError
	if err == nil || !asError(err, &notFound) {
		t.Fatalf("err = %v, want task not found", err)
	}
}

func TestEditTaskToolTurnsAScheduleOff(t *testing.T) {
	class, service := newTaskToolsFixture(t)
	fields := createFields()
	fields.Schedule = ptr("0 9 * * 1")
	created, err := class.Create(context.Background(), fields)
	if err != nil {
		t.Fatal(err)
	}
	var made struct{ ID string }
	if err := json.Unmarshal([]byte(created), &made); err != nil {
		t.Fatal(err)
	}
	off := ""
	if _, err := class.Edit(context.Background(), made.ID, TaskChange{Schedule: &off}); err != nil {
		t.Fatal(err)
	}
	task, err := service.GetTask(context.Background(), made.ID)
	if err != nil {
		t.Fatal(err)
	}
	if task.Schedule != nil || task.Timezone != nil {
		t.Fatalf("schedule = %v, timezone = %v, want both gone", task.Schedule, task.Timezone)
	}
}

func TestTaskToolsCanChangeNeitherTheStatusNorThePin(t *testing.T) {
	class, service := newTaskToolsFixture(t)
	created, err := class.Create(context.Background(), createFields())
	if err != nil {
		t.Fatal(err)
	}
	var made struct{ ID string }
	if err := json.Unmarshal([]byte(created), &made); err != nil {
		t.Fatal(err)
	}
	if _, err := service.SetPinned(made.ID, true); err != nil {
		t.Fatal(err)
	}
	before, err := service.GetTask(context.Background(), made.ID)
	if err != nil {
		t.Fatal(err)
	}
	instruction := "Something else"
	if _, err := class.Edit(context.Background(), made.ID, TaskChange{Instruction: &instruction}); err != nil {
		t.Fatal(err)
	}
	after, err := service.GetTask(context.Background(), made.ID)
	if err != nil {
		t.Fatal(err)
	}
	if !after.Pinned || after.Status != before.Status || after.Disabled != before.Disabled {
		t.Fatalf("an edit changed the pin, status or disabled state: %+v", after)
	}
}

func intPtr(value int) *int { return &value }

func asError[T error](err error, target *T) bool {
	value, ok := err.(T)
	if ok {
		*target = value
	}
	return ok
}
