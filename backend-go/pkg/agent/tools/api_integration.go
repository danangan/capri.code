package tools

import (
	"context"
	"encoding/json"
	"fmt"
	"net/url"
	"regexp"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/api_integration"
	"github.com/danangan/capri/backend-go/pkg/llm"
)

var apiMethods = []string{"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}

const (
	apiTimeoutSeconds = 120
	apiStatusMarker   = "\nHTTP status: "
)

var headerPattern = regexp.MustCompile(`^[A-Za-z0-9-]+:[^\r\n]*$`)

type IntegrationError struct{ Message string }

func (e *IntegrationError) Error() string { return e.Message }

// BuildURL returns path under the base URL, or a full URL under it. It refuses any
// other host, so the secret is only sent to the API it's for.
func BuildURL(integration api_integration.ApiIntegration, path string) (string, error) {
	base := integration.BaseURL
	rawURL := path
	if !strings.Contains(path, "://") {
		rawURL = base + "/" + strings.TrimLeft(path, "/")
	}
	parts, err := url.Parse(rawURL)
	if err != nil {
		return "", &IntegrationError{Message: fmt.Sprintf("Refused: %s only accepts URLs under %s", integration.Name, base)}
	}
	baseParts, err := url.Parse(base)
	if err != nil {
		return "", &IntegrationError{Message: fmt.Sprintf("Refused: %s only accepts URLs under %s", integration.Name, base)}
	}
	sameOrigin := parts.Scheme == baseParts.Scheme && strings.EqualFold(parts.Host, baseParts.Host)
	underBase := parts.Path == baseParts.Path ||
		strings.HasPrefix(parts.Path, strings.TrimRight(baseParts.Path, "/")+"/")
	escapes := false
	for _, segment := range strings.Split(parts.Path, "/") {
		if segment == "." || segment == ".." {
			escapes = true
		}
	}
	if !sameOrigin || !underBase || escapes || parts.Fragment != "" {
		return "", &IntegrationError{Message: fmt.Sprintf("Refused: %s only accepts URLs under %s", integration.Name, base)}
	}
	return rawURL, nil
}

const apiAuthEnv = "CAPRI_API_INTEGRATION_BEARER"

// BuildCommand builds the curl command. The integration secret is referenced via
// apiAuthEnv (supplied through sandbox stdin/prelude, not host argv) so it never
// appears in the command string or host process arguments.
func BuildCommand(
	integration api_integration.ApiIntegration,
	rawURL, method string,
	headers []string,
	body *string,
) (string, error) {
	method = strings.ToUpper(method)
	valid := false
	for _, candidate := range apiMethods {
		if candidate == method {
			valid = true
		}
	}
	if !valid {
		return "", &IntegrationError{Message: "Use one of these methods: " + strings.Join(apiMethods, ", ")}
	}
	for _, header := range headers {
		if !headerPattern.MatchString(header) {
			return "", &IntegrationError{Message: fmt.Sprintf("Not a header: %q. Use 'Name: value'", header)}
		}
		name, _, _ := strings.Cut(header, ":")
		if strings.ToLower(strings.TrimSpace(name)) == "authorization" {
			return "", &IntegrationError{Message: "The tool adds the Authorization header itself"}
		}
	}
	args := []string{
		"curl", "-q", "--silent", "--show-error", "--globoff",
		"--max-time", fmt.Sprintf("%d", apiTimeoutSeconds),
		"--request", method,
	}
	quoted := make([]string, 0, len(args)+len(headers)*2+8)
	for _, arg := range args {
		quoted = append(quoted, shellQuote(arg))
	}
	// Double-quoted so the shell expands the env var; the name is a constant (no injection).
	quoted = append(quoted, "--header", "\"Authorization: Bearer ${"+apiAuthEnv+"}\"")
	for _, header := range headers {
		quoted = append(quoted, "--header", shellQuote(header))
	}
	if body != nil {
		quoted = append(quoted, "--data-binary", shellQuote(*body))
	}
	quoted = append(quoted, "--write-out", shellQuote(apiStatusMarker+"%{http_code}\n"), "--", shellQuote(rawURL))
	return strings.Join(quoted, " "), nil
}

func redactIntegration(text, secret string) string {
	if secret == "" {
		return text
	}
	return strings.ReplaceAll(text, secret, "[secret]")
}

// CreateAPITools returns the tools for the user's API integrations. It returns none
// without integrations.
func CreateAPITools(integrations []api_integration.ApiIntegration) []agent.ToolBinding {
	if len(integrations) == 0 {
		return nil
	}
	byName := map[string]api_integration.ApiIntegration{}
	for _, integration := range integrations {
		byName[integration.Name] = integration
	}
	discover := agent.ToolBinding{
		Definition: llm.Tool{
			Type: "function",
			Function: llm.ToolFunction{
				Name:        "discover_api_integrations",
				Description: "List the APIs the user connected: each one's name, description and base URL. Call them with authenticated_curl.",
				Parameters:  map[string]any{"type": "object", "properties": map[string]any{}},
			},
		},
		Run: func(ctx context.Context, toolContext *agent.AgentContext, args map[string]any) (string, error) {
			list := make([]map[string]any, 0, len(integrations))
			for _, integration := range integrations {
				list = append(list, map[string]any{
					"name": integration.Name, "description": integration.Description, "base_url": integration.BaseURL,
				})
			}
			data, err := json.Marshal(list)
			if err != nil {
				return "", err
			}
			return string(data), nil
		},
	}
	curl := agent.ToolBinding{
		Definition: llm.Tool{
			Type: "function",
			Function: llm.ToolFunction{
				Name:        "authenticated_curl",
				Description: "Send an HTTP request with curl, in the sandbox, to an API from discover_api_integrations, and return its response body and HTTP status. The tool adds the API's authentication, so never add an Authorization header. `name` is the integration's name, `path` is relative to its base URL (such as /projects?per_page=5) or a full URL under it, `headers` are 'Name: value' strings (such as 'Content-Type: application/json'), and `body` is sent as is. Only make changes through the API if the user or the task asks for them.",
				Parameters: map[string]any{
					"type": "object",
					"properties": map[string]any{
						"name":    map[string]any{"type": "string", "description": "The integration's name"},
						"path":    map[string]any{"type": "string", "description": "The path under the base URL, or a full URL under it"},
						"method":  map[string]any{"type": "string", "description": "The HTTP method", "default": "GET"},
						"headers": map[string]any{"type": "array", "items": map[string]any{"type": "string"}, "description": "'Name: value' headers"},
						"body":    map[string]any{"type": "string", "description": "The request body"},
					},
					"required": []string{"name", "path"},
				},
			},
		},
		Run: func(ctx context.Context, toolContext *agent.AgentContext, args map[string]any) (string, error) {
			name := stringArg(args, "name")
			integration, ok := byName[name]
			if !ok {
				names := make([]string, 0, len(byName))
				for candidate := range byName {
					names = append(names, candidate)
				}
				return "", &IntegrationError{Message: fmt.Sprintf("There's no API integration named %q. Choose one of: %s", name, strings.Join(names, ", "))}
			}
			rawURL, err := BuildURL(integration, stringArg(args, "path"))
			if err != nil {
				return "", err
			}
			var headers []string
			if values, ok := args["headers"].([]any); ok {
				for _, value := range values {
					if text, ok := value.(string); ok {
						headers = append(headers, text)
					}
				}
			}
			var body *string
			if value, ok := args["body"].(string); ok {
				body = &value
			}
			method := stringArg(args, "method")
			if method == "" {
				method = "GET"
			}
			command, err := BuildCommand(integration, rawURL, method, headers, body)
			if err != nil {
				return "", err
			}
			if err := EnsureSandbox(toolContext); err != nil {
				return "", err
			}
			result := toolContext.SandboxProvider.RunCommand(ctx, toolContext.TaskID, command, []agent.SecretEnv{{Name: apiAuthEnv, Value: integration.Secret}})
			output := result.Stdout
			if result.ReturnCode != 0 {
				output += fmt.Sprintf("\ncurl failed with exit code %d: %s", result.ReturnCode, result.Stderr)
			}
			return redactIntegration(output, integration.Secret), nil
		},
	}
	return []agent.ToolBinding{discover, curl}
}
