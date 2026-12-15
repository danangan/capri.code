// Package router has the API's gin routes and the FastAPI-compatible JSON errors the
// desktop app reads.
package router

import (
	"log/slog"
	"net/http"

	"github.com/gin-gonic/gin"
)

func init() {
	gin.SetMode(gin.ReleaseMode)
}

// New is an engine whose unknown paths and methods answer with JSON errors. Handlers in
// fallback run before them on unknown paths and methods, such as the token check.
func New(fallback ...gin.HandlerFunc) *gin.Engine {
	engine := gin.New()
	engine.HandleMethodNotAllowed = true
	engine.NoRoute(append(fallback, func(c *gin.Context) {
		WriteError(c, http.StatusNotFound, "Not found")
	})...)
	engine.NoMethod(append(fallback, func(c *gin.Context) {
		WriteError(c, http.StatusMethodNotAllowed, "Method not allowed")
	})...)
	return engine
}

func WriteJSON(c *gin.Context, status int, value any) {
	c.JSON(status, value)
}

// WriteError writes {"detail": "..."} like FastAPI's HTTPException.
func WriteError(c *gin.Context, status int, detail string) {
	c.AbortWithStatusJSON(status, gin.H{"detail": detail})
}

// InternalErrorMessage is what a client is told when a request fails unexpectedly, since
// the error itself may name a path, a query or a driver's message.
const InternalErrorMessage = "Internal server error"

// WriteInternalError logs the error with the request that caused it and answers with a
// generic message, so a response never echoes internal details. Known, user-actionable
// errors are mapped by the caller instead.
func WriteInternalError(c *gin.Context, err error) {
	slog.Error("The API could not serve a request",
		"method", c.Request.Method, "path", c.Request.URL.Path, "err", err)
	WriteError(c, http.StatusInternalServerError, InternalErrorMessage)
}

// WriteValidation writes FastAPI's validation error shape, which the UI joins.
func WriteValidation(c *gin.Context, messages ...string) {
	detail := make([]gin.H, 0, len(messages))
	for _, message := range messages {
		detail = append(detail, gin.H{"msg": message})
	}
	c.AbortWithStatusJSON(http.StatusUnprocessableEntity, gin.H{"detail": detail})
}

func DecodeJSON(c *gin.Context, target any) bool {
	if err := c.ShouldBindJSON(target); err != nil {
		WriteValidation(c, "Invalid JSON body")
		return false
	}
	return true
}
