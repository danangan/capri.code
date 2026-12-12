package tools

import (
	"context"
	"fmt"

	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/tasks"
)

// TaskToolBindings expose the tools that create and edit tasks. Only a chat gets them: a
// task run edits nothing while it works.
func TaskToolBindings(class *tasks.TaskTools) []agent.ToolBinding {
	return []agent.ToolBinding{
		{
			Definition:        class.CreateDefinition(),
			NeedsConfirmation: true,
			Run: func(ctx context.Context, agentContext *agent.AgentContext, args map[string]any) (string, error) {
				return class.Create(ctx, tasks.TaskFields{
					Instruction:    stringArg(args, "instruction"),
					Title:          optionalString(args, "title"),
					Repos:          stringList(args, "repos"),
					SystemPrompt:   optionalString(args, "system_prompt"),
					Model:          stringArg(args, "model"),
					TimeoutMinutes: optionalInt(args, "timeout_minutes"),
					Schedule:       optionalString(args, "schedule"),
					Timezone:       optionalString(args, "timezone"),
				})
			},
		},
		{
			Definition:        class.EditDefinition(),
			NeedsConfirmation: true,
			Run: func(ctx context.Context, agentContext *agent.AgentContext, args map[string]any) (string, error) {
				taskID := stringArg(args, "task_id")
				if taskID == "" {
					return "", fmt.Errorf("give the task_id, from list_tasks")
				}
				return class.Edit(ctx, taskID, tasks.TaskChange{
					Title:          optionalString(args, "title"),
					Instruction:    optionalString(args, "instruction"),
					Repos:          optionalStringList(args, "repos"),
					SystemPrompt:   optionalString(args, "system_prompt"),
					Model:          optionalString(args, "model"),
					TimeoutMinutes: optionalInt(args, "timeout_minutes"),
					Schedule:       optionalString(args, "schedule"),
					Timezone:       optionalString(args, "timezone"),
				})
			},
		},
	}
}

// optionalString is a string the call may leave out, which is nil then. An empty one is
// still set, so validation can refuse it where it can't be empty.
func optionalString(args map[string]any, name string) *string {
	text, ok := args[name].(string)
	if !ok {
		return nil
	}
	return &text
}

// optionalInt is an integer the call may leave out, which is nil then.
func optionalInt(args map[string]any, name string) *int {
	if _, ok := args[name]; !ok {
		return nil
	}
	value := intArg(args, name)
	return &value
}

func stringList(args map[string]any, name string) []string {
	list := optionalStringList(args, name)
	if list == nil {
		return nil
	}
	return *list
}

// optionalStringList is a list of strings the call may leave out, which is nil then.
func optionalStringList(args map[string]any, name string) *[]string {
	value, ok := args[name]
	if !ok {
		return nil
	}
	items := []string{}
	if list, isList := value.([]any); isList {
		for _, item := range list {
			if text, isText := item.(string); isText {
				items = append(items, text)
			}
		}
	}
	return &items
}
