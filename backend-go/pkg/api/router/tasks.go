package router

import (
	"net/http"
	"strconv"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/tasks"
)

type bulkDeleteTaskBody struct {
	IDs []string `json:"ids"`
}

// parseTaskBody validates a task the way the tasks package does for the chat's task
// tools. current is the task's saved schedule, which an update may keep even if CheckCron
// no longer accepts it.
func parseTaskBody(w http.ResponseWriter, body tasks.TaskFields, current *string) (tasks.TaskDTO, bool) {
	dto, err := tasks.ValidateTask(body, current)
	if err != nil {
		WriteValidation(w, err.Error())
		return tasks.TaskDTO{}, false
	}
	return dto, true
}

func CreateTaskRouter(service *tasks.TaskService) *Router {
	r := New()
	r.Handle(http.MethodPost, "/tasks", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body tasks.TaskFields
		if !DecodeJSON(w, request, &body) {
			return
		}
		dto, ok := parseTaskBody(w, body, nil)
		if !ok {
			return
		}
		taskID, err := service.CreateTask(dto)
		if err != nil {
			WriteInternalError(w, request, err)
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
		page, err := service.ListTasks(request.Context(), limit, offset, strings.TrimSpace(search), statuses, scheduled, pinned)
		if err != nil {
			WriteInternalError(w, request, err)
			return
		}
		WriteJSON(w, http.StatusOK, page)
	})

	r.Handle(http.MethodGet, "/tasks/{task_id}", func(w http.ResponseWriter, request *http.Request, params Params) {
		task, err := service.GetTask(request.Context(), params["task_id"])
		if err != nil {
			writeTaskError(w, request, err)
			return
		}
		WriteJSON(w, http.StatusOK, task)
	})

	r.Handle(http.MethodGet, "/tasks/{task_id}/tokens", func(w http.ResponseWriter, request *http.Request, params Params) {
		tokens, err := service.GetTaskTokens(request.Context(), params["task_id"])
		if err != nil {
			writeTaskError(w, request, err)
			return
		}
		WriteJSON(w, http.StatusOK, tokens)
	})

	r.Handle(http.MethodPatch, "/tasks/{task_id}", func(w http.ResponseWriter, request *http.Request, params Params) {
		var body tasks.TaskFields
		if !DecodeJSON(w, request, &body) {
			return
		}
		existing, err := service.GetTask(request.Context(), params["task_id"])
		if err != nil {
			writeTaskError(w, request, err)
			return
		}
		dto, ok := parseTaskBody(w, body, existing.Schedule)
		if !ok {
			return
		}
		task, err := service.UpdateTask(request.Context(), params["task_id"], dto)
		if err != nil {
			writeTaskError(w, request, err)
			return
		}
		WriteJSON(w, http.StatusOK, task)
	})

	r.Handle(http.MethodPost, "/tasks/{task_id}/pin", func(w http.ResponseWriter, request *http.Request, params Params) {
		task, err := service.SetPinned(params["task_id"], true)
		if err != nil {
			writeTaskError(w, request, err)
			return
		}
		WriteJSON(w, http.StatusOK, task)
	})

	r.Handle(http.MethodPost, "/tasks/{task_id}/unpin", func(w http.ResponseWriter, request *http.Request, params Params) {
		task, err := service.SetPinned(params["task_id"], false)
		if err != nil {
			writeTaskError(w, request, err)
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
		page, err := service.ListRuns(request.Context(), params["task_id"], limit, offset, status, order)
		if err != nil {
			writeTaskError(w, request, err)
			return
		}
		WriteJSON(w, http.StatusOK, page)
	})

	r.Handle(http.MethodGet, "/runs/{run_id}", func(w http.ResponseWriter, request *http.Request, params Params) {
		run, err := service.GetRunDetail(request.Context(), params["run_id"])
		if err != nil {
			writeTaskError(w, request, err)
			return
		}
		WriteJSON(w, http.StatusOK, run)
	})

	r.Handle(http.MethodGet, "/runs/{run_id}/logs", func(w http.ResponseWriter, request *http.Request, params Params) {
		limit, offset, ok := pagination(w, request)
		if !ok {
			return
		}
		query := request.URL.Query()
		order := query.Get("order")
		if order == "" {
			order = "asc"
		}
		if order != "asc" && order != "desc" {
			WriteValidation(w, "order must be asc or desc")
			return
		}
		search := query.Get("search")
		if len(search) > 200 {
			WriteValidation(w, "search must be at most 200 characters")
			return
		}
		page, err := service.GetRunLogs(request.Context(), params["run_id"], limit, offset, order, search)
		if err != nil {
			writeTaskError(w, request, err)
			return
		}
		WriteJSON(w, http.StatusOK, page)
	})

	r.Handle(http.MethodGet, "/runs/{run_id}/logs/latest", func(w http.ResponseWriter, request *http.Request, params Params) {
		log, err := service.GetLatestRunLog(request.Context(), params["run_id"])
		if err != nil {
			writeTaskError(w, request, err)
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
				writeTaskError(w, request, err)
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
			WriteInternalError(w, request, err)
			return
		}
		WriteJSON(w, http.StatusOK, map[string][]string{"kept": kept})
	})

	r.Handle(http.MethodDelete, "/tasks/{task_id}", func(w http.ResponseWriter, request *http.Request, params Params) {
		if err := service.DeleteTask(params["task_id"]); err != nil {
			writeTaskError(w, request, err)
			return
		}
		w.WriteHeader(http.StatusNoContent)
	})
	return r
}

func writeTaskError(w http.ResponseWriter, request *http.Request, err error) {
	switch typed := err.(type) {
	case *tasks.TaskNotFoundError:
		WriteError(w, http.StatusNotFound, "Task not found")
	case *tasks.RunNotFoundError:
		WriteError(w, http.StatusNotFound, "Run not found")
	case *tasks.TaskConflictError:
		WriteError(w, http.StatusConflict, typed.Message)
	default:
		WriteInternalError(w, request, err)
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
