package router

import (
	"net/http"
	"strconv"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/tasks"
	"github.com/gin-gonic/gin"
)

type bulkDeleteTaskBody struct {
	IDs []string `json:"ids"`
}

// parseTaskBody validates a task the way the tasks package does for the chat's task
// tools. current is the task's saved schedule, which an update may keep even if CheckCron
// no longer accepts it.
func parseTaskBody(c *gin.Context, body tasks.TaskFields, current *string) (tasks.TaskDTO, bool) {
	dto, err := tasks.ValidateTask(body, current)
	if err != nil {
		WriteValidation(c, err.Error())
		return tasks.TaskDTO{}, false
	}
	return dto, true
}

func AddTaskRoutes(r gin.IRoutes, service *tasks.TaskService) {
	r.POST("/tasks", func(c *gin.Context) {
		var body tasks.TaskFields
		if !DecodeJSON(c, &body) {
			return
		}
		dto, ok := parseTaskBody(c, body, nil)
		if !ok {
			return
		}
		taskID, err := service.CreateTask(dto)
		if err != nil {
			WriteInternalError(c, err)
			return
		}
		WriteJSON(c, http.StatusAccepted, map[string]string{"id": taskID})
	})

	r.GET("/tasks", func(c *gin.Context) {
		limit, offset, ok := pagination(c)
		if !ok {
			return
		}
		search := c.Query("search")
		if len(search) > 200 {
			WriteValidation(c, "search must be at most 200 characters")
			return
		}
		var statuses []tasks.TaskStatus
		if raw := c.Query("status"); raw != "" {
			status := tasks.TaskStatus(raw)
			if !validTaskStatus(status) {
				WriteValidation(c, "status is not a task status")
				return
			}
			statuses = []tasks.TaskStatus{status}
		}
		var scheduled *bool
		if raw := c.Query("scheduled"); raw != "" {
			value, err := strconv.ParseBool(raw)
			if err != nil {
				WriteValidation(c, "scheduled must be a boolean")
				return
			}
			scheduled = &value
		}
		var pinned *bool
		if raw := c.Query("pinned"); raw != "" {
			value, err := strconv.ParseBool(raw)
			if err != nil {
				WriteValidation(c, "pinned must be a boolean")
				return
			}
			pinned = &value
		}
		page, err := service.ListTasks(c.Request.Context(), limit, offset, strings.TrimSpace(search), statuses, scheduled, pinned)
		if err != nil {
			WriteInternalError(c, err)
			return
		}
		WriteJSON(c, http.StatusOK, page)
	})

	r.GET("/tasks/:task_id", func(c *gin.Context) {
		task, err := service.GetTask(c.Request.Context(), c.Param("task_id"))
		if err != nil {
			writeTaskError(c, err)
			return
		}
		WriteJSON(c, http.StatusOK, task)
	})

	r.GET("/tasks/:task_id/tokens", func(c *gin.Context) {
		tokens, err := service.GetTaskTokens(c.Request.Context(), c.Param("task_id"))
		if err != nil {
			writeTaskError(c, err)
			return
		}
		WriteJSON(c, http.StatusOK, tokens)
	})

	r.PATCH("/tasks/:task_id", func(c *gin.Context) {
		var body tasks.TaskFields
		if !DecodeJSON(c, &body) {
			return
		}
		existing, err := service.GetTask(c.Request.Context(), c.Param("task_id"))
		if err != nil {
			writeTaskError(c, err)
			return
		}
		dto, ok := parseTaskBody(c, body, existing.Schedule)
		if !ok {
			return
		}
		task, err := service.UpdateTask(c.Request.Context(), c.Param("task_id"), dto)
		if err != nil {
			writeTaskError(c, err)
			return
		}
		WriteJSON(c, http.StatusOK, task)
	})

	r.POST("/tasks/:task_id/pin", func(c *gin.Context) {
		task, err := service.SetPinned(c.Param("task_id"), true)
		if err != nil {
			writeTaskError(c, err)
			return
		}
		WriteJSON(c, http.StatusOK, task)
	})

	r.POST("/tasks/:task_id/unpin", func(c *gin.Context) {
		task, err := service.SetPinned(c.Param("task_id"), false)
		if err != nil {
			writeTaskError(c, err)
			return
		}
		WriteJSON(c, http.StatusOK, task)
	})

	r.GET("/tasks/:task_id/runs", func(c *gin.Context) {
		limit, offset, ok := pagination(c)
		if !ok {
			return
		}
		var status *tasks.RunStatus
		if raw := c.Query("status"); raw != "" {
			value := tasks.RunStatus(raw)
			if !validRunStatus(value) {
				WriteValidation(c, "status is not a run status")
				return
			}
			status = &value
		}
		order := c.Query("order")
		if order == "" {
			order = "desc"
		}
		if order != "asc" && order != "desc" {
			WriteValidation(c, "order must be asc or desc")
			return
		}
		page, err := service.ListRuns(c.Request.Context(), c.Param("task_id"), limit, offset, status, order)
		if err != nil {
			writeTaskError(c, err)
			return
		}
		WriteJSON(c, http.StatusOK, page)
	})

	r.GET("/runs/:run_id", func(c *gin.Context) {
		run, err := service.GetRunDetail(c.Request.Context(), c.Param("run_id"))
		if err != nil {
			writeTaskError(c, err)
			return
		}
		WriteJSON(c, http.StatusOK, run)
	})

	r.GET("/runs/:run_id/logs", func(c *gin.Context) {
		limit, offset, ok := pagination(c)
		if !ok {
			return
		}
		order := c.Query("order")
		if order == "" {
			order = "asc"
		}
		if order != "asc" && order != "desc" {
			WriteValidation(c, "order must be asc or desc")
			return
		}
		search := c.Query("search")
		if len(search) > 200 {
			WriteValidation(c, "search must be at most 200 characters")
			return
		}
		page, err := service.GetRunLogs(c.Request.Context(), c.Param("run_id"), limit, offset, order, search)
		if err != nil {
			writeTaskError(c, err)
			return
		}
		WriteJSON(c, http.StatusOK, page)
	})

	r.GET("/runs/:run_id/logs/latest", func(c *gin.Context) {
		log, err := service.GetLatestRunLog(c.Request.Context(), c.Param("run_id"))
		if err != nil {
			writeTaskError(c, err)
			return
		}
		WriteJSON(c, http.StatusOK, log)
	})

	for _, action := range []string{"retry", "cancel", "disable", "enable"} {
		action := action
		r.POST("/tasks/:task_id/"+action, func(c *gin.Context) {
			var err error
			switch action {
			case "retry":
				err = service.RetryTask(c.Param("task_id"))
			case "cancel":
				err = service.CancelTask(c.Param("task_id"))
			case "disable":
				err = service.DisableTask(c.Param("task_id"))
			case "enable":
				err = service.EnableTask(c.Param("task_id"))
			}
			if err != nil {
				writeTaskError(c, err)
				return
			}
			WriteJSON(c, http.StatusAccepted, nil)
		})
	}

	r.POST("/tasks/bulk-delete", func(c *gin.Context) {
		var body bulkDeleteTaskBody
		if !DecodeJSON(c, &body) {
			return
		}
		if len(body.IDs) < 1 || len(body.IDs) > 100 {
			WriteValidation(c, "ids must have between 1 and 100 items")
			return
		}
		kept, err := service.DeleteTasks(body.IDs)
		if err != nil {
			WriteInternalError(c, err)
			return
		}
		WriteJSON(c, http.StatusOK, map[string][]string{"kept": kept})
	})

	r.DELETE("/tasks/:task_id", func(c *gin.Context) {
		if err := service.DeleteTask(c.Param("task_id")); err != nil {
			writeTaskError(c, err)
			return
		}
		c.Status(http.StatusNoContent)
	})
}

func writeTaskError(c *gin.Context, err error) {
	switch typed := err.(type) {
	case *tasks.TaskNotFoundError:
		WriteError(c, http.StatusNotFound, "Task not found")
	case *tasks.RunNotFoundError:
		WriteError(c, http.StatusNotFound, "Run not found")
	case *tasks.TaskConflictError:
		WriteError(c, http.StatusConflict, typed.Message)
	default:
		WriteInternalError(c, err)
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
