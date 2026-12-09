package evals

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"strings"
	"time"

	"github.com/jackdanger/deepeval-go/models"
)

// Judge is the LLM that grades the agents: any OpenAI-compatible server, or Anthropic's
// API. deepeval-go's own OpenAI adapter can't change the server's address.
type Judge struct {
	Settings LLMSettings
	Client   *http.Client
	// Sent as x-opencode-session to opencode's servers, which require it, as the agents do
	Session string
}

func NewJudge(settings LLMSettings) *Judge {
	return &Judge{Settings: settings, Client: &http.Client{Timeout: 10 * time.Minute}, Session: NewID()}
}

func (j *Judge) Name() string { return j.Settings.Model }

func (j *Judge) SupportsStructuredOutput() bool { return j.Settings.Provider == "openai" }

func (j *Judge) Generate(ctx context.Context, prompt string) (string, error) {
	if j.Settings.Provider == "anthropic" {
		return j.anthropic(ctx, prompt)
	}
	return j.openAI(ctx, prompt, nil)
}

// GenerateWithSchema returns JSON. Anthropic has no JSON mode, so the prompt asks for it
// and the reply's JSON object is taken out of any surrounding text.
func (j *Judge) GenerateWithSchema(ctx context.Context, prompt string, req models.SchemaRequest) (string, error) {
	if j.Settings.Provider == "anthropic" {
		text, err := j.anthropic(ctx, prompt+"\n\nRespond with only a JSON object.")
		return jsonObject(text), err
	}
	format := map[string]any{"type": "json_object"}
	if req.Schema != nil {
		format = map[string]any{
			"type":        "json_schema",
			"json_schema": map[string]any{"name": "response", "schema": req.Schema},
		}
	}
	text, err := j.openAI(ctx, prompt, format)
	return jsonObject(text), err
}

func (j *Judge) openAI(ctx context.Context, prompt string, format map[string]any) (string, error) {
	body := map[string]any{
		"model":    j.Settings.Model,
		"messages": []map[string]string{{"role": "user", "content": prompt}},
	}
	if format != nil {
		body["response_format"] = format
	}
	var reply struct {
		Choices []struct {
			Message struct {
				Content string `json:"content"`
			} `json:"message"`
		} `json:"choices"`
	}
	url := strings.TrimRight(j.Settings.BaseURL, "/") + "/chat/completions"
	headers := map[string]string{"Authorization": "Bearer " + j.Settings.APIKey}
	if strings.Contains(strings.ToLower(j.Settings.BaseURL), "opencode") {
		headers["x-opencode-session"] = j.Session
	}
	if err := j.post(ctx, url, headers, body, &reply); err != nil {
		return "", err
	}
	if len(reply.Choices) == 0 {
		return "", fmt.Errorf("judge: no choices in the reply")
	}
	return reply.Choices[0].Message.Content, nil
}

func (j *Judge) anthropic(ctx context.Context, prompt string) (string, error) {
	body := map[string]any{
		"model":      j.Settings.Model,
		"max_tokens": 4096,
		"messages":   []map[string]string{{"role": "user", "content": prompt}},
	}
	var reply struct {
		Content []struct {
			Type string `json:"type"`
			Text string `json:"text"`
		} `json:"content"`
	}
	url := strings.TrimSuffix(strings.TrimRight(j.Settings.BaseURL, "/"), "/v1") + "/v1/messages"
	headers := map[string]string{"x-api-key": j.Settings.APIKey, "anthropic-version": "2023-06-01"}
	if err := j.post(ctx, url, headers, body, &reply); err != nil {
		return "", err
	}
	var text strings.Builder
	for _, block := range reply.Content {
		if block.Type == "text" {
			text.WriteString(block.Text)
		}
	}
	return text.String(), nil
}

func (j *Judge) post(ctx context.Context, url string, headers map[string]string, body, reply any) error {
	encoded, err := json.Marshal(body)
	if err != nil {
		return err
	}
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, url, bytes.NewReader(encoded))
	if err != nil {
		return err
	}
	request.Header.Set("Content-Type", "application/json")
	for key, value := range headers {
		request.Header.Set(key, value)
	}
	response, err := j.Client.Do(request)
	if err != nil {
		return fmt.Errorf("judge: %w", err)
	}
	defer response.Body.Close()
	data, err := io.ReadAll(response.Body)
	if err != nil {
		return err
	}
	if response.StatusCode >= 300 {
		return fmt.Errorf("judge: %s: %s", response.Status, Truncate(string(data), 500))
	}
	return json.Unmarshal(data, reply)
}

// jsonObject is the text from its first `{` to its last `}`, which drops code fences and
// any reasoning around the JSON.
func jsonObject(text string) string {
	start, end := strings.Index(text, "{"), strings.LastIndex(text, "}")
	if start == -1 || end < start {
		return text
	}
	return text[start : end+1]
}

var _ models.LLM = (*Judge)(nil)
