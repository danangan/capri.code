package llm

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/url"
	"regexp"
	"strings"
	"sync"
	"time"

	"github.com/tmc/langchaingo/llms"
	langchainopenai "github.com/tmc/langchaingo/llms/openai"
)

const defaultTimeout = 600 * time.Second

// OpenAIChat is the OpenAI-compatible chat model the agents, titles and skill
// extraction use. It runs on langchaingo's OpenAI client.
type OpenAIChat struct {
	BaseURL string
	APIKey  string
	Model   string
	Timeout time.Duration
	Headers map[string]string

	once  sync.Once
	model *langchainopenai.LLM
	err   error
	host  string
}

func NewOpenAIChat(baseURL, apiKey, model string) *OpenAIChat {
	return &OpenAIChat{
		BaseURL: strings.TrimRight(baseURL, "/"), APIKey: apiKey, Model: model,
		Timeout: defaultTimeout,
	}
}

func (c *OpenAIChat) langchain() (*langchainopenai.LLM, error) {
	c.once.Do(func() {
		if parsed, err := url.Parse(c.BaseURL); err == nil {
			c.host = parsed.Host
		}
		token := c.APIKey
		if token == "" {
			// Local servers often take any key, but langchaingo requires one
			token = "none"
		}
		timeout := c.Timeout
		if timeout == 0 {
			timeout = defaultTimeout
		}
		client := &httpClient{
			chat:    c,
			timeout: timeout,
			base:    http.DefaultTransport,
		}
		model, err := langchainopenai.New(
			langchainopenai.WithBaseURL(c.BaseURL),
			langchainopenai.WithToken(token),
			langchainopenai.WithModel(c.Model),
			langchainopenai.WithHTTPClient(client),
		)
		c.model, c.err = model, err
	})
	return c.model, c.err
}

// GenerateContent is the call into langchaingo's model. Its errors are given the server
// and model, as the settings and runs show them.
func (c *OpenAIChat) GenerateContent(ctx context.Context, messages []llms.MessageContent, options ...llms.CallOption) (*llms.ContentResponse, error) {
	model, err := c.langchain()
	if err != nil {
		return nil, err
	}
	response, err := model.GenerateContent(ctx, messages, options...)
	return response, c.wrapError(err)
}

// Complete sends a non-streaming request, for titles and skill extraction.
func (c *OpenAIChat) Complete(ctx context.Context, messages []ChatMessage, tools []Tool, forceTool string) (ChatMessage, Usage, error) {
	options := []llms.CallOption{llms.WithTools(langchainTools(tools))}
	if forceTool != "" {
		options = append(options, llms.WithToolChoice(map[string]any{
			"type": "function", "function": map[string]any{"name": forceTool},
		}))
	}
	response, err := c.GenerateContent(ctx, messageContents(messages), options...)
	if err != nil {
		return ChatMessage{}, Usage{}, err
	}
	return choiceMessage(response)
}

// Stream sends a streaming request, calls onToken as the text arrives, and returns the
// assembled message. toolCalls are assembled from their deltas. It sends the request
// again if the connection died before it streamed text to someone who sees it. A task
// passes no onToken, so a cut stream there is safe to send again.
func (c *OpenAIChat) Stream(
	ctx context.Context,
	messages []ChatMessage,
	tools []Tool,
	onToken func(string),
) (ChatMessage, Usage, error) {
	for attempt := 0; ; attempt++ {
		var streamed strings.Builder
		stream := func(_ context.Context, chunk []byte) error {
			if !isTextChunk(chunk) {
				return nil
			}
			streamed.Write(chunk)
			if onToken != nil {
				onToken(string(chunk))
			}
			return nil
		}
		response, err := c.GenerateContent(ctx, messageContents(messages),
			llms.WithTools(langchainTools(tools)), llms.WithStreamingFunc(stream))
		if err == nil {
			return choiceMessage(response)
		}
		// Streaming the text again would show it twice
		shown := onToken != nil && streamed.Len() > 0
		if shown || attempt >= transientRetries || !isTransient(err) {
			return ChatMessage{Role: "assistant", Content: streamed.String()}, Usage{}, transientError(err)
		}
		if err := wait(ctx, time.Duration(attempt+1)*transientRetryDelay); err != nil {
			return ChatMessage{Role: "assistant", Content: streamed.String()}, Usage{}, err
		}
	}
}

type ToolCall struct {
	ID    string `json:"id"`
	Name  string `json:"name"`
	Args  string `json:"args"`
	Error string `json:"error,omitempty"`
}

type ChatMessage struct {
	Role         string     `json:"role"`
	Content      string     `json:"content"`
	Reasoning    string     `json:"reasoning,omitempty"`
	ToolCalls    []ToolCall `json:"tool_calls,omitempty"`
	ToolCallID   string     `json:"tool_call_id,omitempty"`
	Name         string     `json:"name,omitempty"`
	Failed       bool       `json:"failed,omitempty"`
	InputTokens  int        `json:"input_tokens,omitempty"`
	OutputTokens int        `json:"output_tokens,omitempty"`
}

type Usage struct {
	InputTokens  int `json:"input_tokens"`
	OutputTokens int `json:"output_tokens"`
}

type ToolFunction struct {
	Name        string         `json:"name"`
	Description string         `json:"description"`
	Parameters  map[string]any `json:"parameters"`
}

type Tool struct {
	Type     string       `json:"type"`
	Function ToolFunction `json:"function"`
}

func messageContents(messages []ChatMessage) []llms.MessageContent {
	out := make([]llms.MessageContent, 0, len(messages))
	for _, message := range messages {
		out = append(out, messageContent(message))
	}
	return out
}

func messageContent(message ChatMessage) llms.MessageContent {
	switch message.Role {
	case "assistant":
		parts := make([]llms.ContentPart, 0, len(message.ToolCalls)+1)
		if message.Content != "" {
			parts = append(parts, llms.TextContent{Text: message.Content})
		}
		for _, call := range message.ToolCalls {
			parts = append(parts, llms.ToolCall{
				ID: call.ID, Type: "function",
				FunctionCall: &llms.FunctionCall{Name: call.Name, Arguments: call.Args},
			})
		}
		if len(parts) == 0 {
			parts = append(parts, llms.TextContent{Text: ""})
		}
		return llms.MessageContent{Role: llms.ChatMessageTypeAI, Parts: parts}
	case "tool":
		content := message.Content
		if content == "" {
			// Gateways that translate to the Responses API send an empty result as a null
			// output, which it rejects
			content = "(no output)"
		}
		return llms.MessageContent{
			Role: llms.ChatMessageTypeTool,
			Parts: []llms.ContentPart{llms.ToolCallResponse{
				ToolCallID: message.ToolCallID, Name: message.Name, Content: content,
			}},
		}
	case "system":
		return llms.TextParts(llms.ChatMessageTypeSystem, message.Content)
	default:
		return llms.TextParts(llms.ChatMessageTypeHuman, message.Content)
	}
}

func langchainTools(tools []Tool) []llms.Tool {
	out := make([]llms.Tool, 0, len(tools))
	for _, tool := range tools {
		out = append(out, llms.Tool{
			Type: "function",
			Function: &llms.FunctionDefinition{
				Name:        tool.Function.Name,
				Description: tool.Function.Description,
				Parameters:  tool.Function.Parameters,
			},
		})
	}
	return out
}

func choiceMessage(response *llms.ContentResponse) (ChatMessage, Usage, error) {
	if response == nil || len(response.Choices) == 0 {
		return ChatMessage{}, Usage{}, fmt.Errorf("the LLM server returned no choices")
	}
	choice := response.Choices[0]
	message := ChatMessage{
		Role:      "assistant",
		Content:   choice.Content,
		Reasoning: choice.ReasoningContent,
	}
	for _, call := range choice.ToolCalls {
		if call.FunctionCall == nil {
			continue
		}
		message.ToolCalls = append(message.ToolCalls, ToolCall{
			ID: call.ID, Name: call.FunctionCall.Name, Args: call.FunctionCall.Arguments,
		})
	}
	// Older OpenAI-compatible servers answer with a function call instead
	if len(message.ToolCalls) == 0 && choice.FuncCall != nil {
		message.ToolCalls = append(message.ToolCalls, ToolCall{
			Name: choice.FuncCall.Name, Args: choice.FuncCall.Arguments,
		})
	}
	return message, usageFrom(choice), nil
}

func usageFrom(choice *llms.ContentChoice) Usage {
	return Usage{
		InputTokens:  intValue(choice.GenerationInfo, "PromptTokens"),
		OutputTokens: intValue(choice.GenerationInfo, "CompletionTokens"),
	}
}

func intValue(info map[string]any, key string) int {
	switch value := info[key].(type) {
	case int:
		return value
	case int64:
		return int(value)
	case float64:
		return int(value)
	case json.Number:
		n, _ := value.Int64()
		return int(n)
	}
	return 0
}

// isTextChunk is whether a streamed chunk is model text. langchaingo also passes the
// marshaled deltas of function and tool calls through the same callback, which the UI
// must not show.
func isTextChunk(chunk []byte) bool {
	if len(chunk) == 0 {
		return false
	}
	var calls []struct {
		Index    *int   `json:"index"`
		ID       string `json:"id"`
		Type     string `json:"type"`
		Function *struct {
			Name      string `json:"name"`
			Arguments string `json:"arguments"`
		} `json:"function"`
	}
	if json.Unmarshal(chunk, &calls) == nil {
		for _, call := range calls {
			if call.Index != nil || call.ID != "" || call.Type != "" || call.Function != nil {
				return false
			}
		}
	}
	var call struct {
		Name      string `json:"name"`
		Arguments string `json:"arguments"`
	}
	if json.Unmarshal(chunk, &call) == nil && (call.Name != "" || call.Arguments != "") {
		return false
	}
	return true
}

var statusError = regexp.MustCompile(`API returned unexpected status code: (\d+)(?:: (.*))?`)

// wrapError gives the server and model for an HTTP error, as the settings and runs show
// them.
func (c *OpenAIChat) wrapError(err error) error {
	if err == nil {
		return nil
	}
	if errors.Is(err, context.Canceled) || errors.Is(err, context.DeadlineExceeded) {
		return err
	}
	if match := statusError.FindStringSubmatch(err.Error()); match != nil {
		detail := match[2]
		if detail == "" {
			// langchaingo only passes on a JSON error.message
			detail = "no error detail in the response"
		}
		return fmt.Errorf("the LLM server (%s) returned HTTP %s for model %s: %s", c.host, match[1], c.Model, detail)
	}
	return transientError(err)
}
