// Package api_integration mirrors core/api_integration.
package api_integration

type AuthMethod = string

const BearerToken AuthMethod = "bearer_token"

type NewApiIntegration struct {
	Name        string
	Description string
	AuthMethod  AuthMethod
	BaseURL     string
	Secret      string
}

// ApiIntegration has its secret, for the agent's tools.
type ApiIntegration struct {
	Name        string
	Description string
	AuthMethod  AuthMethod
	BaseURL     string
	Secret      string
}
