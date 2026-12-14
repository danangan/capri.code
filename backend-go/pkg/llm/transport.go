package llm

import (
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

// A connection the OS kept can fail the next request, such as after the computer
// sleeps, or a multiplexed one can be reset for every request on it. Sending a request
// again is safe, since nothing was answered.
const transientRetries = 3

var transientRetryDelay = 500 * time.Millisecond

// httpClient is the Doer langchaingo's OpenAI client uses. It adds the chat's headers and
// retries a request whose connection died.
type httpClient struct {
	chat    *OpenAIChat
	timeout time.Duration
	base    http.RoundTripper
}

func (c *httpClient) Do(request *http.Request) (*http.Response, error) {
	client := &http.Client{
		Timeout:   c.timeout,
		Transport: &chatTransport{chat: c.chat, base: c.base},
	}
	return client.Do(request)
}

type chatTransport struct {
	chat *OpenAIChat
	base http.RoundTripper
}

func (t *chatTransport) RoundTrip(request *http.Request) (*http.Response, error) {
	var body []byte
	if request.Body != nil {
		var err error
		body, err = io.ReadAll(request.Body)
		request.Body.Close()
		if err != nil {
			return nil, err
		}
		body = withoutTemperature(body)
	}
	for attempt := 0; ; attempt++ {
		attemptRequest := request.Clone(request.Context())
		if body != nil {
			attemptRequest.Body = io.NopCloser(bytes.NewReader(body))
			attemptRequest.ContentLength = int64(len(body))
		}
		for name, value := range t.chat.Headers {
			attemptRequest.Header.Set(name, value)
		}
		response, err := t.base.RoundTrip(attemptRequest)
		if err == nil {
			return response, nil
		}
		if attempt >= transientRetries || !isTransient(err) {
			return nil, transientError(err)
		}
		if err := wait(request.Context(), time.Duration(attempt+1)*transientRetryDelay); err != nil {
			return nil, err
		}
	}
}

// withoutTemperature drops the temperature langchaingo sends, so every model gets one
// plain OpenAI request and the provider's default. langchaingo decides from the model
// name, which the provider/model IDs no longer match, and some models reject any value.
func withoutTemperature(body []byte) []byte {
	var fields map[string]json.RawMessage
	if json.Unmarshal(body, &fields) != nil {
		return body
	}
	if _, ok := fields["temperature"]; !ok {
		return body
	}
	delete(fields, "temperature")
	out, err := json.Marshal(fields)
	if err != nil {
		return body
	}
	return out
}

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
	if !isTransient(err) || strings.HasPrefix(err.Error(), "the connection to the LLM gateway failed") {
		return err
	}
	return fmt.Errorf("the connection to the LLM gateway failed: %w", err)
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
