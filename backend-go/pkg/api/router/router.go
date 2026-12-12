// Package router has a small method-and-path router with the
// FastAPI-compatible JSON errors the desktop app reads.
package router

import (
	"encoding/json"
	"log/slog"
	"net/http"
	"strings"
)

type Params map[string]string

type Handler func(http.ResponseWriter, *http.Request, Params)

type route struct {
	method   string
	segments []string
	handler  Handler
}

type Router struct {
	routes []route
}

func New() *Router { return &Router{} }

// Handle adds a route with {name} placeholders.
func (r *Router) Handle(method, pattern string, handler Handler) {
	r.routes = append(r.routes, route{method: method, segments: split(pattern), handler: handler})
}

func (r *Router) Add(other *Router) {
	r.routes = append(r.routes, other.routes...)
}

func (r *Router) ServeHTTP(w http.ResponseWriter, request *http.Request) {
	path := split(request.URL.Path)
	pathMatched := false
	for _, candidate := range r.routes {
		params, ok := match(candidate.segments, path)
		if !ok {
			continue
		}
		pathMatched = true
		if candidate.method == request.Method {
			candidate.handler(w, request, params)
			return
		}
	}
	if pathMatched {
		WriteError(w, http.StatusMethodNotAllowed, "Method not allowed")
		return
	}
	WriteError(w, http.StatusNotFound, "Not found")
}

func split(path string) []string {
	trimmed := strings.Trim(path, "/")
	if trimmed == "" {
		return nil
	}
	return strings.Split(trimmed, "/")
}

func match(pattern, path []string) (Params, bool) {
	if len(pattern) != len(path) {
		return nil, false
	}
	params := Params{}
	for i, segment := range pattern {
		if strings.HasPrefix(segment, "{") && strings.HasSuffix(segment, "}") {
			params[segment[1:len(segment)-1]] = path[i]
			continue
		}
		if segment != path[i] {
			return nil, false
		}
	}
	return params, true
}

func WriteJSON(w http.ResponseWriter, status int, value any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(value)
}

// WriteError writes {"detail": "..."} like FastAPI's HTTPException.
func WriteError(w http.ResponseWriter, status int, detail string) {
	WriteJSON(w, status, map[string]any{"detail": detail})
}

// InternalErrorMessage is what a client is told when a request fails unexpectedly, since
// the error itself may name a path, a query or a driver's message.
const InternalErrorMessage = "Internal server error"

// WriteInternalError logs the error with the request that caused it and answers with a
// generic message, so a response never echoes internal details. Known, user-actionable
// errors are mapped by the caller instead.
func WriteInternalError(w http.ResponseWriter, request *http.Request, err error) {
	slog.Error("The API could not serve a request",
		"method", request.Method, "path", request.URL.Path, "err", err)
	WriteError(w, http.StatusInternalServerError, InternalErrorMessage)
}

// WriteValidation writes FastAPI's validation error shape, which the UI joins.
func WriteValidation(w http.ResponseWriter, messages ...string) {
	detail := make([]map[string]string, 0, len(messages))
	for _, message := range messages {
		detail = append(detail, map[string]string{"msg": message})
	}
	WriteJSON(w, http.StatusUnprocessableEntity, map[string]any{"detail": detail})
}

func DecodeJSON(w http.ResponseWriter, request *http.Request, target any) bool {
	defer request.Body.Close()
	decoder := json.NewDecoder(request.Body)
	if err := decoder.Decode(target); err != nil {
		WriteValidation(w, "Invalid JSON body")
		return false
	}
	return true
}
