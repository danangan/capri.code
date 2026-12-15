package router

import (
	"fmt"
	"net/http"
	"strconv"

	"github.com/danangan/capri/backend-go/pkg/usage"
	"github.com/gin-gonic/gin"
)

// AddUsageRoutes serves /usage, the tokens the runs and the chats used each day.
func AddUsageRoutes(r gin.IRoutes, service *usage.UsageService) {
	r.GET("/usage", func(c *gin.Context) {
		days := usage.Days7
		if raw := c.Query("days"); raw != "" {
			parsed, err := strconv.Atoi(raw)
			if err != nil || parsed < 1 || parsed > usage.MaxDays {
				WriteValidation(c, fmt.Sprintf("days must be between 1 and %d", usage.MaxDays))
				return
			}
			days = parsed
		}
		result, err := service.Get(days)
		if err != nil {
			WriteInternalError(c, err)
			return
		}
		WriteJSON(c, http.StatusOK, result)
	})
}
