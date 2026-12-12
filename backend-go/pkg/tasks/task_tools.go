package tasks

import (
	"context"
	"fmt"

	"github.com/danangan/capri/backend-go/pkg/llm"
)

// TaskTools let the chat agent create and edit tasks, with the same validation as the
// API's POST /tasks and PATCH /tasks/{task_id}. They need no sandbox. A task's status,
// pin state and disabled state keep their own actions, so the tools can't change them.
type TaskTools struct {
	TaskService *TaskService
}

func (t *TaskTools) CreateDefinition() llm.Tool {
	return llm.Tool{
		Type: "function",
		Function: llm.ToolFunction{
			Name:        "create_task",
			Description: "Create a task, once or on a schedule. It returns the new task's ID and title. Describe the change to the user, then use it; don't create a task the user didn't ask for.",
			Parameters: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"instruction": map[string]any{"type": "string", "description": "What the task should do, as specific as the user would be with a teammate"},
					"title":       map[string]any{"type": "string", "description": "Optional: a short name for the task, 1 to 80 characters"},
					"repos": map[string]any{
						"type":        "array",
						"items":       map[string]any{"type": "string"},
						"description": "Optional: the repositories to work in, each as owner/name",
					},
					"model":           map[string]any{"type": "string", "description": "The model the run uses, such as the chat's model"},
					"system_prompt":   map[string]any{"type": "string", "description": "Optional: instructions to give the agent a role or an output format, 1 to 20000 characters"},
					"timeout_minutes": map[string]any{"type": "integer", "default": DefaultTimeoutMinutes, "description": fmt.Sprintf("Optional: how long a run may take, 1 to %d minutes", MaxTimeoutMinutes)},
					"schedule":        map[string]any{"type": "string", "description": "Optional: a 5-field cron schedule, such as '0 9 * * 1' for Mondays at 09:00. Without it the task runs once."},
					"timezone":        map[string]any{"type": "string", "description": "Optional: the IANA time zone the schedule is in, such as 'Europe/Berlin'. Defaults to UTC."},
				},
				"required": []string{"instruction", "model"},
			},
		},
	}
}

func (t *TaskTools) EditDefinition() llm.Tool {
	return llm.Tool{
		Type: "function",
		Function: llm.ToolFunction{
			Name:        "edit_task",
			Description: "Change the fields you pass on an existing task, from list_tasks or get_task. The other fields keep their value, and it returns the updated task. Use it to tune a task the user described; don't change a task they didn't name.",
			Parameters: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"task_id":     map[string]any{"type": "string", "description": "The task's ID, from list_tasks"},
					"instruction": map[string]any{"type": "string", "description": "What the task should do"},
					"title":       map[string]any{"type": "string", "description": "A short name for the task, 1 to 80 characters"},
					"repos": map[string]any{
						"type":        "array",
						"items":       map[string]any{"type": "string"},
						"description": "The repositories to work in, each as owner/name. An empty list removes them.",
					},
					"model":           map[string]any{"type": "string", "description": "The model the next run uses"},
					"system_prompt":   map[string]any{"type": "string", "description": "Instructions that give the agent a role or an output format, 1 to 20000 characters"},
					"timeout_minutes": map[string]any{"type": "integer", "description": fmt.Sprintf("How long a run may take, 1 to %d minutes", MaxTimeoutMinutes)},
					"schedule":        map[string]any{"type": "string", "description": "A 5-field cron schedule, such as '0 9 * * 1' for Mondays at 09:00. An empty string makes it a one-time task."},
					"timezone":        map[string]any{"type": "string", "description": "The IANA time zone the schedule is in, such as 'Europe/Berlin'. Defaults to UTC."},
				},
				"required": []string{"task_id"},
			},
		},
	}
}

// Create validates the fields like POST /tasks, saves the task and returns its ID and
// title as JSON.
func (t *TaskTools) Create(ctx context.Context, fields TaskFields) (string, error) {
	dto, err := ValidateTask(fields, nil)
	if err != nil {
		return "", err
	}
	taskID, err := t.TaskService.CreateTask(dto)
	if err != nil {
		return "", err
	}
	task, err := t.TaskService.GetTask(ctx, taskID)
	if err != nil {
		return "", err
	}
	return toJSON(map[string]any{"id": task.ID, "title": task.Title, "status": task.Status})
}

// Edit applies a change to a task the way PATCH /tasks/{task_id} does, validates the
// result and returns the updated task as JSON. A task that isn't there is an error.
func (t *TaskTools) Edit(ctx context.Context, taskID string, change TaskChange) (string, error) {
	existing, err := t.TaskService.GetTask(ctx, taskID)
	if err != nil {
		return "", err
	}
	dto, err := ValidateTask(change.Apply(FieldsOf(existing)), existing.Schedule)
	if err != nil {
		return "", err
	}
	task, err := t.TaskService.UpdateTask(ctx, taskID, dto)
	if err != nil {
		return "", err
	}
	return toJSON(task)
}
