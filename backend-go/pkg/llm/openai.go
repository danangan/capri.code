package llm

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"strings"
	"syscall"
	"time"
)

// OpenAIChat is the OpenAI-compatible chat model the agents, titles and skill
// extraction use.
type OpenAIChat struct {
	BaseURL string
	APIKey  string
	Model   string
	Timeout time.Duration
	Headers map[string]string
}

func NewOpenAIChat(baseURL, apiKey, model string) *OpenAIChat {
	return &OpenAIChat{BaseURL: strings.TrimRight(baseURL, "/"), APIKey: apiKey, Model: model, Timeout: 600 * time.Second}
}

// A connection the OS kept can fail the next request, such as after the computer
// sleeps, or a multiplexed one can be reset for every request on it. Sending a request
// again is safe, since nothing was answered.
const transientRetries = 3

var transientRetryDelay = 500 * time.Millisecond

// isTransient is whether a failed request is worth sending again.
func isTransient(err error) bool {
	switch {
	case err == nil, errors.Is(err, context.Canceled), errors.Is(err, context.DeadlineExceeded):
		return false
	case errors.Is(err, io.EOF), errors.Is(err, io.ErrUnexpectedEOF):
		return true
	case errors.Is(err, syscall.ECONNRESET), errors.Is(err, syscall.ECONNABORTED),
		errors.Is(err, syscall.EPIPE), errors.Is(err, net.ErrClosed):
		return true
	}
	message := strings.ToLower(err.Error())
	for _, text := range []string{
		"connection reset by peer",
		"broken pipe",
		"server closed idle connection",
		"use of closed network connection",
		"stream error",
		"goaway",
	} {
		if strings.Contains(message, text) {
			return true
		}
	}
	return false
}

// transientError explains the failure that retries couldn't fix.
func transientError(err error) error {
	if !isTransient(err) {
		return err
	}
	return fmt.Errorf("the connection to the LLM server failed: %w", err)
}

// wait sleeps for delay, or returns the context's error if it ends first.
func wait(ctx context.Context, delay time.Duration) error {
	timer := time.NewTimer(delay)
	defer timer.Stop()
	select {
	case <-ctx.Done():
		return ctx.Err()
	case <-timer.C:
		return nil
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

// requestMessage converts the agent's messages to the API's format.
func (c *OpenAIChat) requestMessage(message ChatMessage) map[string]any {
	out := map[string]any{"role": message.Role}
	if message.Role == "assistant" {
		if message.Content != "" {
			out["content"] = message.Content
		} else {
			out["content"] = nil
		}
		if len(message.ToolCalls) > 0 {
			calls := make([]map[string]any, 0, len(message.ToolCalls))
			for _, call := range message.ToolCalls {
				calls = append(calls, map[string]any{
					"id":   call.ID,
					"type": "function",
					"function": map[string]any{
						"name": call.Name, "arguments": call.Args,
					},
				})
			}
			out["tool_calls"] = calls
		}
		return out
	}
	out["content"] = message.Content
	if message.Role == "tool" {
		// Gateways that translate to the Responses API send an empty result as a null
		// output, which it rejects
		if message.Content == "" {
			out["content"] = "(no output)"
		}
		// No name: it isn't part of a tool message, and some gateways reject it
		out["tool_call_id"] = message.ToolCallID
	}
	return out
}

type completionRequest struct {
	Model      string           `json:"model"`
	Messages   []map[string]any `json:"messages"`
	Tools      []Tool           `json:"tools,omitempty"`
	Stream     bool             `json:"stream"`
	ToolChoice any              `json:"tool_choice,omitempty"`
	// Streamed responses only report usage when asked to
	StreamOptions *streamOptions `json:"stream_options,omitempty"`
}

type streamOptions struct {
	IncludeUsage bool `json:"include_usage"`
}

type completionResponse struct {
	Choices []struct {
		Message struct {
			Content          string `json:"content"`
			ReasoningContent string `json:"reasoning_content"`
			ToolCalls        []struct {
				ID       string `json:"id"`
				Function struct {
					Name      string `json:"name"`
					Arguments string `json:"arguments"`
				} `json:"function"`
			} `json:"tool_calls"`
		} `json:"message"`
		FinishReason string `json:"finish_reason"`
	} `json:"choices"`
	Usage struct {
		PromptTokens     int `json:"prompt_tokens"`
		CompletionTokens int `json:"completion_tokens"`
	} `json:"usage"`
	Error struct {
		Message string `json:"message"`
	} `json:"error"`
}

// Complete sends a non-streaming request, for titles and skill extraction.
func (c *OpenAIChat) Complete(ctx context.Context, messages []ChatMessage, tools []Tool, forceTool string) (ChatMessage, Usage, error) {
	request := completionRequest{Model: c.Model, Stream: false, Tools: tools}
	for _, message := range messages {
		request.Messages = append(request.Messages, c.requestMessage(message))
	}
	if forceTool != "" {
		request.ToolChoice = map[string]any{"type": "function", "function": map[string]any{"name": forceTool}}
	}
	body, err := c.do(ctx, request, false)
	if err != nil {
		return ChatMessage{}, Usage{}, err
	}
	var response completionResponse
	if err := json.Unmarshal(body, &response); err != nil {
		return ChatMessage{}, Usage{}, err
	}
	if response.Error.Message != "" {
		return ChatMessage{}, Usage{}, fmt.Errorf("%s", response.Error.Message)
	}
	if len(response.Choices) == 0 {
		return ChatMessage{}, Usage{}, fmt.Errorf("the LLM server returned no choices")
	}
	choice := response.Choices[0]
	message := ChatMessage{
		Role:      "assistant",
		Content:   choice.Message.Content,
		Reasoning: choice.Message.ReasoningContent,
	}
	for _, call := range choice.Message.ToolCalls {
		message.ToolCalls = append(message.ToolCalls, ToolCall{ID: call.ID, Name: call.Function.Name, Args: call.Function.Arguments})
	}
	return message, Usage{InputTokens: response.Usage.PromptTokens, OutputTokens: response.Usage.CompletionTokens}, nil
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
		message, usage, err := c.streamOnce(ctx, messages, tools, onToken)
		// Streaming text again would show it twice
		streamed := onToken != nil && message.Content != ""
		if err == nil || streamed || attempt >= transientRetries || !isTransient(err) {
			return message, usage, transientError(err)
		}
		if err := wait(ctx, time.Duration(attempt+1)*transientRetryDelay); err != nil {
			return message, usage, err
		}
	}
}

func (c *OpenAIChat) streamOnce(
	ctx context.Context,
	messages []ChatMessage,
	tools []Tool,
	onToken func(string),
) (ChatMessage, Usage, error) {
	request := completionRequest{Model: c.Model, Stream: true, Tools: tools, StreamOptions: &streamOptions{IncludeUsage: true}}
	for _, message := range messages {
		request.Messages = append(request.Messages, c.requestMessage(message))
	}
	response, err := c.post(ctx, request)
	if err != nil {
		return ChatMessage{}, Usage{}, err
	}
	defer response.Body.Close()

	message := ChatMessage{Role: "assistant"}
	usage := Usage{}
	type partialCall struct {
		id, name string
		args     strings.Builder
	}
	calls := map[int]*partialCall{}
	order := []int{}
	scanner := bufio.NewScanner(response.Body)
	scanner.Buffer(make([]byte, 0, 64*1024), 10<<20)
	for scanner.Scan() {
		line := scanner.Text()
		data, ok := strings.CutPrefix(line, "data:")
		if !ok {
			continue
		}
		data = strings.TrimSpace(data)
		if data == "[DONE]" {
			break
		}
		var chunk struct {
			Choices []struct {
				Delta struct {
					Content          string `json:"content"`
					ReasoningContent string `json:"reasoning_content"`
					ToolCalls        []struct {
						Index    int    `json:"index"`
						ID       string `json:"id"`
						Function struct {
							Name      string `json:"name"`
							Arguments string `json:"arguments"`
						} `json:"function"`
					} `json:"tool_calls"`
				} `json:"delta"`
			} `json:"choices"`
			Usage struct {
				PromptTokens     int `json:"prompt_tokens"`
				CompletionTokens int `json:"completion_tokens"`
			} `json:"usage"`
			Error struct {
				Message string `json:"message"`
			} `json:"error"`
		}
		if err := json.Unmarshal([]byte(data), &chunk); err != nil {
			continue
		}
		if chunk.Error.Message != "" {
			return ChatMessage{}, usage, fmt.Errorf("%s", chunk.Error.Message)
		}
		if chunk.Usage.PromptTokens > 0 || chunk.Usage.CompletionTokens > 0 {
			usage.InputTokens = chunk.Usage.PromptTokens
			usage.OutputTokens = chunk.Usage.CompletionTokens
		}
		for _, choice := range chunk.Choices {
			delta := choice.Delta
			if delta.ReasoningContent != "" {
				message.Reasoning += delta.ReasoningContent
			}
			if delta.Content != "" {
				message.Content += delta.Content
				if onToken != nil {
					onToken(delta.Content)
				}
			}
			for _, call := range delta.ToolCalls {
				partial, ok := calls[call.Index]
				if !ok {
					partial = &partialCall{}
					calls[call.Index] = partial
					order = append(order, call.Index)
				}
				if call.ID != "" {
					partial.id = call.ID
				}
				if call.Function.Name != "" {
					partial.name += call.Function.Name
				}
				partial.args.WriteString(call.Function.Arguments)
			}
		}
	}
	if err := scanner.Err(); err != nil {
		return message, usage, err
	}
	for _, index := range order {
		partial := calls[index]
		message.ToolCalls = append(message.ToolCalls, ToolCall{
			ID: partial.id, Name: partial.name, Args: partial.args.String(),
		})
	}
	return message, usage, nil
}

func (c *OpenAIChat) do(ctx context.Context, request completionRequest, stream bool) ([]byte, error) {
	for attempt := 0; ; attempt++ {
		response, err := c.post(ctx, request)
		if err != nil {
			return nil, err
		}
		body, err := io.ReadAll(io.LimitReader(response.Body, 50<<20))
		response.Body.Close()
		if err == nil {
			return body, nil
		}
		if attempt >= transientRetries || !isTransient(err) {
			return nil, transientError(err)
		}
		if err := wait(ctx, time.Duration(attempt+1)*transientRetryDelay); err != nil {
			return nil, err
		}
	}
}

func (c *OpenAIChat) post(ctx context.Context, request completionRequest) (*http.Response, error) {
	body, err := json.Marshal(request)
	if err != nil {
		return nil, err
	}
	timeout := c.Timeout
	if timeout == 0 {
		timeout = 600 * time.Second
	}
	client := &http.Client{Timeout: timeout}
	for attempt := 0; ; attempt++ {
		req, err := http.NewRequestWithContext(ctx, http.MethodPost, c.BaseURL+"/chat/completions", bytes.NewReader(body))
		if err != nil {
			return nil, err
		}
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("Authorization", "Bearer "+c.APIKey)
		for name, value := range c.Headers {
			req.Header.Set(name, value)
		}
		response, err := client.Do(req)
		if err == nil {
			if response.StatusCode < 400 {
				return response, nil
			}
			data, _ := io.ReadAll(io.LimitReader(response.Body, 10<<20))
			response.Body.Close()
			var payload struct {
				Error struct {
					Message string `json:"message"`
				} `json:"error"`
			}
			detail := truncate(string(data), 300)
			if json.Unmarshal(data, &payload) == nil && payload.Error.Message != "" {
				detail = payload.Error.Message
			}
			return nil, fmt.Errorf("the LLM server (%s) returned HTTP %d for model %s: %s", req.URL.Host, response.StatusCode, c.Model, detail)
		}
		if attempt >= transientRetries || !isTransient(err) {
			return nil, transientError(err)
		}
		if err := wait(ctx, time.Duration(attempt+1)*transientRetryDelay); err != nil {
			return nil, err
		}
	}
}
