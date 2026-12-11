package router

import (
	"fmt"
	"net/http"
	"strconv"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/tasks"
)

type taskBody struct {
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

type bulkDeleteTaskBody struct {
	IDs []string `json:"ids"`
}

// parseTaskBody validates a task. current is the task's saved schedule, which an update
// may keep even if CheckCron no longer accepts it.
func parseTaskBody(w http.ResponseWriter, body taskBody, current *string) (tasks.TaskDTO, bool) {
	dto := tasks.TaskDTO{
		Instruction: strings.TrimSpace(body.Instruction), Repos: body.Repos,
		Model: stringPtr(strings.TrimSpace(body.Model)), TimeoutMinutes: tasks.DefaultTimeoutMinutes,
	}
	if body.Title != nil {
		title := strings.TrimSpace(*body.Title)
		if title == "" || len(title) > 80 {
			WriteValidation(w, "title must be between 1 and 80 characters")
			return tasks.TaskDTO{}, false
		}
		dto.Title = &title
	}
	if dto.Instruction == "" {
		WriteValidation(w, "instruction must not be empty")
		return tasks.TaskDTO{}, false
	}
	if len(dto.Repos) == 0 && body.Repo != nil {
		dto.Repos = []string{*body.Repo}
	}
	if !validateRepos(w, dto.Repos) {
		return tasks.TaskDTO{}, false
	}
	if body.SystemPrompt != nil {
		prompt := strings.TrimSpace(*body.SystemPrompt)
		if prompt == "" || len(prompt) > 20000 {
			WriteValidation(w, "system_prompt must be between 1 and 20000 characters")
			return tasks.TaskDTO{}, false
		}
		dto.SystemPrompt = &prompt
	}
	if dto.Model == nil || *dto.Model == "" {
		WriteValidation(w, "model must not be empty")
		return tasks.TaskDTO{}, false
	}
	if body.TimeoutMinutes != nil {
		if *body.TimeoutMinutes < 1 || *body.TimeoutMinutes > tasks.MaxTimeoutMinutes {
			WriteValidation(w, fmt.Sprintf("timeout_minutes must be between 1 and %d", tasks.MaxTimeoutMinutes))
			return tasks.TaskDTO{}, false
		}
		dto.TimeoutMinutes = *body.TimeoutMinutes
	}
	// A missing time zone and an empty one both mean UTC
	timezone := tasks.NormalizeTimezone(body.Timezone)
	if _, err := tasks.CheckTimezone(timezone); err != nil {
		WriteValidation(w, "timezone must be a known time zone")
		return tasks.TaskDTO{}, false
	}
	if body.Schedule != nil {
		schedule := strings.TrimSpace(*body.Schedule)
		normalized, err := tasks.CheckCron(schedule)
		if err != nil && current != nil && strings.Join(strings.Fields(schedule), " ") == *current {
			normalized, err = *current, nil
		}
		if err != nil {
			WriteValidation(w, err.Error())
			return tasks.TaskDTO{}, false
		}
		dto.Schedule = &normalized
		dto.Timezone = &timezone
	}
	if body.Disabled != nil && *body.Disabled && dto.Schedule == nil {
		WriteValidation(w, "only a scheduled task can be disabled")
		return tasks.TaskDTO{}, false
	}
	dto.Disabled = body.Disabled
	return dto, true
}

func CreateTaskRouter(service *tasks.TaskService) *Router {
	r := New()
	r.Handle(http.MethodPost, "/tasks", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body taskBody
		if !DecodeJSON(w, request, &body) {
			return
		}
		dto, ok := parseTaskBody(w, body, nil)
		if !ok {
			return
		}
		taskID, err := service.CreateTask(dto)
		if err != nil {
			WriteError(w, http.StatusInternalServerError, err.Error())
			return
		}
		WriteJSON(w, http.StatusAccepted, map[string]string{"id": taskID})
	})

	r.Handle(http.MethodGet, "/tasks", func(w http.ResponseWriter, request *http.Request, params Params) {
		limit, offset, ok := pagination(w, request)
		if !ok {
			return
		}
		query := request.URL.Query()
		search := query.Get("search")
		if len(search) > 200 {
			WriteValidation(w, "search must be at most 200 characters")
			return
		}
		var statuses []tasks.TaskStatus
		if raw := query.Get("status"); raw != "" {
			status := tasks.TaskStatus(raw)
			if !validTaskStatus(status) {
				WriteValidation(w, "status is not a task status")
				return
			}
			statuses = []tasks.TaskStatus{status}
		}
		var scheduled *bool
		if raw := query.Get("scheduled"); raw != "" {
			value, err := strconv.ParseBool(raw)
			if err != nil {
				WriteValidation(w, "scheduled must be a boolean")
				return
			}
			scheduled = &value
		}
		var pinned *bool
		if raw := query.Get("pinned"); raw != "" {
			value, err := strconv.ParseBool(raw)
			if err != nil {
				WriteValidation(w, "pinned must be a boolean")
				return
			}
			pinned = &value
		}
		page, err := service.ListTasks(limit, offset, search, statuses, scheduled, pinned)
		if err != nil {
			WriteError(w, http.StatusInternalServerError, err.Error())
			return
		}
		WriteJSON(w, http.StatusOK, page)
	})

	r.Handle(http.MethodGet, "/tasks/{task_id}", func(w http.ResponseWriter, request *http.Request, params Params) {
		task, err := service.GetTask(params["task_id"])
		if err != nil {
			writeTaskError(w, err)
			return
		}
		WriteJSON(w, http.StatusOK, task)
	})

	r.Handle(http.MethodPatch, "/tasks/{task_id}", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body taskBody
		if !DecodeJSON(w, request, &body) {
			return
		}
		existing, err := service.GetTask(params["task_id"])
		if err != nil {
			writeTaskError(w, err)
			return
		}
		dto, ok := parseTaskBody(w, body, existing.Schedule)
		if !ok {
			return
		}
		task, err := service.UpdateTask(params["task_id"], dto)
		if err != nil {
			writeTaskError(w, err)
			return
		}
		WriteJSON(w, http.StatusOK, task)
	})

	r.Handle(http.MethodPost, "/tasks/{task_id}/pin", func(w http.ResponseWriter, request *http.Request, params Params) {
		task, err := service.SetPinned(params["task_id"], true)
		if err != nil {
			writeTaskError(w, err)
			return
		}
		WriteJSON(w, http.StatusOK, task)
	})

	r.Handle(http.MethodPost, "/tasks/{task_id}/unpin", func(w http.ResponseWriter, request *http.Request, params Params) {
		task, err := service.SetPinned(params["task_id"], false)
		if err != nil {
			writeTaskError(w, err)
			return
		}
		WriteJSON(w, http.StatusOK, task)
	})

	r.Handle(http.MethodGet, "/tasks/{task_id}/runs", func(w http.ResponseWriter, request *http.Request, params Params) {
		limit, offset, ok := pagination(w, request)
		if !ok {
			return
		}
		query := request.URL.Query()
		var status *tasks.RunStatus
		if raw := query.Get("status"); raw != "" {
			value := tasks.RunStatus(raw)
			if !validRunStatus(value) {
				WriteValidation(w, "status is not a run status")
				return
			}
			status = &value
		}
		order := query.Get("order")
		if order == "" {
			order = "desc"
		}
		if order != "asc" && order != "desc" {
			WriteValidation(w, "order must be asc or desc")
			return
		}
		page, err := service.ListRuns(params["task_id"], limit, offset, status, order)
		if err != nil {
			writeTaskError(w, err)
			return
		}
		WriteJSON(w, http.StatusOK, page)
	})

	r.Handle(http.MethodGet, "/runs/{run_id}/logs", func(w http.ResponseWriter, request *http.Request, params Params) {
		limit, offset, ok := pagination(w, request)
		if !ok {
			return
		}
		order := request.URL.Query().Get("order")
		if order == "" {
			order = "asc"
		}
		if order != "asc" && order != "desc" {
			WriteValidation(w, "order must be asc or desc")
			return
		}
		page, err := service.GetRunLogs(params["run_id"], limit, offset, order)
		if err != nil {
			writeTaskError(w, err)
			return
		}
		WriteJSON(w, http.StatusOK, page)
	})

	r.Handle(http.MethodGet, "/runs/{run_id}/logs/latest", func(w http.ResponseWriter, request *http.Request, params Params) {
		log, err := service.GetLatestRunLog(params["run_id"])
		if err != nil {
			writeTaskError(w, err)
			return
		}
		WriteJSON(w, http.StatusOK, log)
	})

	for _, action := range []string{"retry", "cancel", "disable", "enable"} {
		action := action
		r.Handle(http.MethodPost, "/tasks/{task_id}/"+action, func(w http.ResponseWriter, request *http.Request, params Params) {
			var err error
			switch action {
			case "retry":
				err = service.RetryTask(params["task_id"])
			case "cancel":
				err = service.CancelTask(params["task_id"])
			case "disable":
				err = service.DisableTask(params["task_id"])
			case "enable":
				err = service.EnableTask(params["task_id"])
			}
			if err != nil {
				writeTaskError(w, err)
				return
			}
			WriteJSON(w, http.StatusAccepted, nil)
		})
	}

	r.Handle(http.MethodPost, "/tasks/bulk-delete", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body bulkDeleteTaskBody
		if !DecodeJSON(w, request, &body) {
			return
		}
		if len(body.IDs) < 1 || len(body.IDs) > 100 {
			WriteValidation(w, "ids must have between 1 and 100 items")
			return
		}
		kept, err := service.DeleteTasks(body.IDs)
		if err != nil {
			WriteError(w, http.StatusInternalServerError, err.Error())
			return
		}
		WriteJSON(w, http.StatusOK, map[string][]string{"kept": kept})
	})

	r.Handle(http.MethodDelete, "/tasks/{task_id}", func(w http.ResponseWriter, request *http.Request, params Params) {
		if err := service.DeleteTask(params["task_id"]); err != nil {
			writeTaskError(w, err)
			return
		}
		w.WriteHeader(http.StatusNoContent)
	})
	return r
}

func writeTaskError(w http.ResponseWriter, err error) {
	switch typed := err.(type) {
	case *tasks.TaskNotFoundError:
		WriteError(w, http.StatusNotFound, "Task not found")
	case *tasks.TaskConflictError:
		WriteError(w, http.StatusConflict, typed.Message)
	default:
		WriteError(w, http.StatusInternalServerError, err.Error())
	}
}

func validTaskStatus(status tasks.TaskStatus) bool {
	switch status {
	case tasks.TaskScheduled, tasks.TaskPending, tasks.TaskRunning, tasks.TaskSuccess,
		tasks.TaskFailed, tasks.TaskCancelling, tasks.TaskCancelled, tasks.TaskInterrupted:
		return true
	}
	return false
}

func validRunStatus(status tasks.RunStatus) bool {
	switch status {
	case tasks.RunRunning, tasks.RunSuccess, tasks.RunFailed, tasks.RunCancelling,
		tasks.RunCancelled, tasks.RunInterrupted:
		return true
	}
	return false
}

func stringPtr(value string) *string { return &value }
