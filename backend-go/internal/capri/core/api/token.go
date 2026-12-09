// Package api mirrors core/api: the HTTP server, its routers and token.
package api

import (
	"crypto/hmac"
	"errors"
	"net/http"
	"os"
	"strings"

	"github.com/danangrahma/capri-backend-go/internal/capri/core/api/router"
)

// The API's password. The desktop app creates a new one each time it starts, and gives
// it to the API in an environment variable, so it isn't stored anywhere.
const TokenEnv = "CAPRI_API_TOKEN"
const MinTokenChars = 32

// TakeToken removes it from the environment, so the API's subprocesses don't get it.
func TakeToken() (string, error) {
	token := strings.TrimSpace(os.Getenv(TokenEnv))
	_ = os.Unsetenv(TokenEnv)
	if len(token) < MinTokenChars {
		return "", errors.New("Set " + TokenEnv + " to a secret of at least 32 characters")
	}
	return token, nil
}

// BearerTokenCheck rejects requests without the API token.
func BearerTokenCheck(token string, next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		sent := ""
		if header := r.Header.Get("Authorization"); header != "" {
			sent = strings.TrimSpace(strings.TrimPrefix(header, "Bearer "))
		}
		// Takes the same time wherever they differ
		if !hmac.Equal([]byte(sent), []byte(token)) {
			w.Header().Set("WWW-Authenticate", "Bearer")
			router.WriteError(w, http.StatusUnauthorized, "Missing or wrong API token")
			return
		}
		next.ServeHTTP(w, r)
	})
}
