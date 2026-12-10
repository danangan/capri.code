package router

import (
	"fmt"
	"net/http"
	"strconv"

	"github.com/danangan/capri/backend-go/pkg/usage"
)

// CreateUsageRouter serves /usage, the tokens the runs and the chats used each day.
func CreateUsageRouter(service *usage.UsageService) *Router {
	r := New()
	r.Handle(http.MethodGet, "/usage", func(w http.ResponseWriter, request *http.Request, params Params) {
		days := usage.Days7
		if raw := request.URL.Query().Get("days"); raw != "" {
			parsed, err := strconv.Atoi(raw)
			if err != nil || parsed < 1 || parsed > usage.MaxDays {
				WriteValidation(w, fmt.Sprintf("days must be between 1 and %d", usage.MaxDays))
				return
			}
			days = parsed
		}
		result, err := service.Get(days)
		if err != nil {
			WriteError(w, http.StatusInternalServerError, err.Error())
			return
		}
		WriteJSON(w, http.StatusOK, result)
	})
	return r
}
