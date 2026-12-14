// Package llm has the client for the LLM gateway, and the context window lookups the
// other packages share.
package llm

import (
	"errors"
	"time"
)

const LLMTimeoutSeconds = 10

type LLMUnavailableError struct{ Message string }

func (e *LLMUnavailableError) Error() string { return e.Message }

type LLMNotConfiguredError struct{ LLMUnavailableError }

// PickDefaultModel is the preferred model if the providers list it, otherwise the
// first one. Empty if it lists none.
func PickDefaultModel(models []string, preferred string) string {
	for _, model := range models {
		if model == preferred {
			return model
		}
	}
	if len(models) > 0 {
		return models[0]
	}
	return ""
}

// LLMClient lists every provider's models through the gateway.
type LLMClient struct {
	GetEndpoint       func() (Endpoint, error)
	HasProviders      func() bool
	GetPreferredModel func() string
}

func NewLLMClient(getEndpoint func() (Endpoint, error), hasProviders func() bool, getPreferred func() string) *LLMClient {
	return &LLMClient{GetEndpoint: getEndpoint, HasProviders: hasProviders, GetPreferredModel: getPreferred}
}

// ListModels fails only if no provider is set up or the gateway can't be reached. A
// provider that can't be reached is in the result's Errors.
func (c *LLMClient) ListModels() (GatewayModels, error) {
	if !c.HasProviders() {
		return GatewayModels{}, &LLMNotConfiguredError{LLMUnavailableError{Message: "Add an LLM provider in Settings"}}
	}
	deadline := time.Now().Add(gatewayStartupWait)
	for {
		models, err := c.listModels()
		if err == nil || !gatewayStarting(err) || time.Now().After(deadline) {
			return models, err
		}
		time.Sleep(gatewayRetryDelay)
	}
}

// The gateway's launchd agent can still be starting when the app opens
var (
	gatewayStartupWait = 10 * time.Second
	gatewayRetryDelay  = 250 * time.Millisecond
)

func (c *LLMClient) listModels() (GatewayModels, error) {
	endpoint, err := c.GetEndpoint()
	if err != nil {
		return GatewayModels{}, err
	}
	return ListGatewayModels(endpoint, LLMTimeoutSeconds*time.Second)
}

func gatewayStarting(err error) bool {
	var notRunning *GatewayNotRunningError
	var unreachable *GatewayUnreachableError
	return errors.As(err, &notRunning) || errors.As(err, &unreachable)
}

func (c *LLMClient) GetPreferredModelID() string {
	if c.GetPreferredModel == nil {
		return ""
	}
	return c.GetPreferredModel()
}

// GetDefaultModel returns the default, which only exists once a provider answers.
func (c *LLMClient) GetDefaultModel() (string, error) {
	models, err := c.ListModels()
	if err != nil {
		return "", err
	}
	model := PickDefaultModel(models.IDs(), c.GetPreferredModelID())
	if model == "" {
		return "", &LLMUnavailableError{Message: "no LLM provider lists any models"}
	}
	return model, nil
}

func truncate(text string, max int) string {
	if len(text) <= max {
		return text
	}
	return text[:max]
}
