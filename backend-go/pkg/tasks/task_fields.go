package tasks

import (
	"fmt"
	"regexp"
	"strings"
)

// repoPattern is a GitHub repository: owner/name, without a URL or a branch.
var repoPattern = regexp.MustCompile(`^[\w.-]+/[\w.-]+$`)

// ValidRepo is whether a repository is in owner/name form.
func ValidRepo(repo string) bool {
	return repoPattern.MatchString(repo)
}

// TaskValidationError is a field a user or the agent set that the task can't take. The
// API returns it as a 422, and the agent's task tools hand it back to the model.
type TaskValidationError struct{ Message string }

func (e *TaskValidationError) Error() string { return e.Message }

// TaskFields is a task as a create or an edit sends it: what POST /tasks and
// PATCH /tasks/{task_id} read from the body, and what the chat's task tools pass.
type TaskFields struct {
	Title          *string  `json:"title"`
	Instruction    string   `json:"instruction"`
	Repos          []string `json:"repos"`
	Repo           *string  `json:"repo"`
	SystemPrompt   *string  `json:"system_prompt"`
	Model          string   `json:"model"`
	TimeoutMinutes *int     `json:"timeout_minutes"`
	Schedule       *string  `json:"schedule"`
	Timezone       *string  `json:"timezone"`
	Disabled       *bool    `json:"disabled"`
}

// TaskChange is the part of a task an edit changes: a field that isn't nil is set to it,
// and one that is nil keeps the task's value. Empty strings still count as set, so
// validation can refuse them.
type TaskChange struct {
	Title          *string
	Instruction    *string
	Repos          *[]string
	SystemPrompt   *string
	Model          *string
	TimeoutMinutes *int
	Schedule       *string
	Timezone       *string
}

// Apply returns fields with change's non-nil fields in place of theirs. A schedule of ""
// removes the schedule, which turns a scheduled task into a one-time one, and takes the
// time zone with it.
func (c TaskChange) Apply(fields TaskFields) TaskFields {
	if c.Title != nil {
		fields.Title = c.Title
	}
	if c.Instruction != nil {
		fields.Instruction = *c.Instruction
	}
	if c.Repos != nil {
		fields.Repos = *c.Repos
	}
	if c.SystemPrompt != nil {
		fields.SystemPrompt = c.SystemPrompt
	}
	if c.Model != nil {
		fields.Model = *c.Model
	}
	if c.TimeoutMinutes != nil {
		fields.TimeoutMinutes = c.TimeoutMinutes
	}
	if c.Schedule != nil {
		if strings.TrimSpace(*c.Schedule) == "" {
			fields.Schedule = nil
			fields.Timezone = nil
		} else {
			fields.Schedule = c.Schedule
		}
	}
	if c.Timezone != nil && fields.Schedule != nil {
		fields.Timezone = c.Timezone
	}
	return fields
}

// FieldsOf is what an edit starts from: everything the user can change in a task.
func FieldsOf(task *TaskWithStatus) TaskFields {
	model := ""
	if task.Model != nil {
		model = *task.Model
	}
	return TaskFields{
		Title: task.Title, Instruction: task.Instruction, Repos: task.Repos,
		SystemPrompt: task.SystemPrompt, Model: model, TimeoutMinutes: &task.TimeoutMinutes,
		Schedule: task.Schedule, Timezone: task.Timezone,
	}
}

// ValidateTask checks what a create or an edit sets, the way the task form and the API
// do: a title of 1 to 80 characters, an instruction, repositories in owner/name form, a
// model, a timeout within the limit, and a known time zone and a supported cron schedule
// when there's a schedule. current is the task's saved schedule when it's an edit, which
// an update may keep even if CheckCron no longer accepts it.
func ValidateTask(fields TaskFields, current *string) (TaskDTO, error) {
	dto := TaskDTO{
		Instruction: strings.TrimSpace(fields.Instruction), Repos: fields.Repos,
		Model: stringPtr(strings.TrimSpace(fields.Model)), TimeoutMinutes: DefaultTimeoutMinutes,
	}
	if fields.Title != nil {
		title := strings.TrimSpace(*fields.Title)
		if title == "" || len(title) > 80 {
			return TaskDTO{}, &TaskValidationError{"title must be between 1 and 80 characters"}
		}
		dto.Title = &title
	}
	if dto.Instruction == "" {
		return TaskDTO{}, &TaskValidationError{"instruction must not be empty"}
	}
	if len(dto.Repos) == 0 && fields.Repo != nil {
		dto.Repos = []string{*fields.Repo}
	}
	for _, repo := range dto.Repos {
		if !ValidRepo(repo) {
			return TaskDTO{}, &TaskValidationError{"repo must be owner/name"}
		}
	}
	if fields.SystemPrompt != nil {
		prompt := strings.TrimSpace(*fields.SystemPrompt)
		if prompt == "" || len(prompt) > 20000 {
			return TaskDTO{}, &TaskValidationError{"system_prompt must be between 1 and 20000 characters"}
		}
		dto.SystemPrompt = &prompt
	}
	if dto.Model == nil || *dto.Model == "" {
		return TaskDTO{}, &TaskValidationError{"model must not be empty"}
	}
	if fields.TimeoutMinutes != nil {
		if *fields.TimeoutMinutes < 1 || *fields.TimeoutMinutes > MaxTimeoutMinutes {
			return TaskDTO{}, &TaskValidationError{
				fmt.Sprintf("timeout_minutes must be between 1 and %d", MaxTimeoutMinutes),
			}
		}
		dto.TimeoutMinutes = *fields.TimeoutMinutes
	}
	// A missing time zone and an empty one both mean UTC
	timezone := NormalizeTimezone(fields.Timezone)
	if _, err := CheckTimezone(timezone); err != nil {
		return TaskDTO{}, &TaskValidationError{"timezone must be a known time zone"}
	}
	if fields.Schedule != nil {
		schedule := strings.TrimSpace(*fields.Schedule)
		normalized, err := CheckCron(schedule)
		if err != nil && current != nil && strings.Join(strings.Fields(schedule), " ") == *current {
			normalized, err = *current, nil
		}
		if err != nil {
			return TaskDTO{}, &TaskValidationError{err.Error()}
		}
		dto.Schedule = &normalized
		dto.Timezone = &timezone
	}
	if fields.Disabled != nil && *fields.Disabled && dto.Schedule == nil {
		return TaskDTO{}, &TaskValidationError{"only a scheduled task can be disabled"}
	}
	dto.Disabled = fields.Disabled
	return dto, nil
}
