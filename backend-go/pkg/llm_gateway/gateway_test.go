package llm_gateway

import (
	"bufio"
	"bytes"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/settings"
)

const testToken = "gateway-token"

type callFunc func(method, path string, body io.Reader, headers map[string]string) *http.Response

func serve(t *testing.T, providers ...settings.LLMProvider) (*httptest.Server, callFunc) {
	t.Helper()
	gateway := httptest.NewServer(New(testToken, func() []settings.LLMProvider { return providers }))
	t.Cleanup(gateway.Close)
	call := func(method, path string, body io.Reader, headers map[string]string) *http.Response {
		request, err := http.NewRequest(method, gateway.URL+path, body)
		if err != nil {
			t.Fatal(err)
		}
		request.Header.Set("Authorization", "Bearer "+testToken)
		for name, value := range headers {
			request.Header.Set(name, value)
		}
		response, err := http.DefaultClient.Do(request)
		if err != nil {
			t.Fatal(err)
		}
		return response
	}
	return gateway, call
}

func modelsProvider(t *testing.T, handler http.HandlerFunc) *httptest.Server {
	t.Helper()
	server := httptest.NewServer(handler)
	t.Cleanup(server.Close)
	return server
}

func TestGatewayRequiresItsToken(t *testing.T) {
	gateway := httptest.NewServer(New(testToken, func() []settings.LLMProvider { return nil }))
	t.Cleanup(gateway.Close)

	for _, token := range []string{"", "wrong"} {
		request, _ := http.NewRequest(http.MethodGet, gateway.URL+"/healthz", nil)
		if token != "" {
			request.Header.Set("Authorization", "Bearer "+token)
		}
		response, err := http.DefaultClient.Do(request)
		if err != nil {
			t.Fatal(err)
		}
		response.Body.Close()
		if response.StatusCode != http.StatusUnauthorized {
			t.Fatalf("healthz with token %q = %d, want 401", token, response.StatusCode)
		}
	}

	request, _ := http.NewRequest(http.MethodGet, gateway.URL+"/healthz", nil)
	request.Header.Set("Authorization", "Bearer "+testToken)
	response, err := http.DefaultClient.Do(request)
	if err != nil {
		t.Fatal(err)
	}
	response.Body.Close()
	if response.StatusCode != http.StatusNoContent {
		t.Fatalf("healthz = %d, want 204", response.StatusCode)
	}
}

func TestGatewayListsEveryProvidersModels(t *testing.T) {
	var keys []string
	first := modelsProvider(t, func(w http.ResponseWriter, request *http.Request) {
		keys = append(keys, request.Header.Get("Authorization"))
		if request.URL.Path != "/v1/models" {
			http.NotFound(w, request)
			return
		}
		_, _ = io.WriteString(w, `{"object":"list","data":[{"id":"model-a","max_model_len":1000},{"id":"model-b"}]}`)
	})
	second := modelsProvider(t, func(w http.ResponseWriter, request *http.Request) {
		keys = append(keys, request.Header.Get("Authorization"))
		_, _ = io.WriteString(w, `{"object":"list","data":[{"id":"open/model","context_length":2000}]}`)
	})
	_, call := serve(t,
		settings.LLMProvider{Name: "first", APIURL: first.URL + "/v1", APIKey: "key-a"},
		settings.LLMProvider{Name: "second", APIURL: second.URL + "/v1", APIKey: "key-b"},
	)

	response := call(http.MethodGet, "/v1/models", nil, nil)
	defer response.Body.Close()
	var body llm.GatewayModels
	if err := json.NewDecoder(response.Body).Decode(&body); err != nil {
		t.Fatal(err)
	}
	if response.StatusCode != http.StatusOK {
		t.Fatalf("status = %d", response.StatusCode)
	}
	want := []llm.GatewayModel{
		{ID: "first/model-a", Object: "model", OwnedBy: "first", ContextLength: 1000},
		{ID: "first/model-b", Object: "model", OwnedBy: "first"},
		{ID: "second/open/model", Object: "model", OwnedBy: "second", ContextLength: 2000},
	}
	if len(body.Data) != len(want) {
		t.Fatalf("models = %+v, want %+v", body.Data, want)
	}
	for i := range want {
		if body.Data[i] != want[i] {
			t.Fatalf("model %d = %+v, want %+v", i, body.Data[i], want[i])
		}
	}
	if len(body.Errors) != 0 {
		t.Fatalf("errors = %+v", body.Errors)
	}
	joined := strings.Join(keys, ",")
	if !strings.Contains(joined, "key-a") || !strings.Contains(joined, "key-b") {
		t.Fatalf("providers got keys %v", keys)
	}
}

func TestGatewayKeepsTheProvidersItCanList(t *testing.T) {
	good := modelsProvider(t, func(w http.ResponseWriter, request *http.Request) {
		_, _ = io.WriteString(w, `{"object":"list","data":[{"id":"model"}]}`)
	})
	bad := modelsProvider(t, func(w http.ResponseWriter, request *http.Request) {
		w.WriteHeader(http.StatusInternalServerError)
		_, _ = io.WriteString(w, "the server is down")
	})
	_, call := serve(t,
		settings.LLMProvider{Name: "good", APIURL: good.URL + "/v1", APIKey: "key"},
		settings.LLMProvider{Name: "bad", APIURL: bad.URL + "/v1", APIKey: "key"},
	)

	response := call(http.MethodGet, "/v1/models", nil, nil)
	defer response.Body.Close()
	var body llm.GatewayModels
	if err := json.NewDecoder(response.Body).Decode(&body); err != nil {
		t.Fatal(err)
	}
	if len(body.Data) != 1 || body.Data[0].ID != "good/model" {
		t.Fatalf("models = %+v", body.Data)
	}
	if len(body.Errors) != 1 || body.Errors[0].Provider != "bad" {
		t.Fatalf("errors = %+v", body.Errors)
	}
	if !strings.Contains(body.Errors[0].Message, "HTTP 500") {
		t.Fatalf("message = %q", body.Errors[0].Message)
	}
}

func TestGatewayProxiesWithTheUpstreamModelAndKey(t *testing.T) {
	var got struct {
		method  string
		path    string
		auth    string
		session string
		body    map[string]any
	}
	provider := modelsProvider(t, func(w http.ResponseWriter, request *http.Request) {
		got.method, got.path = request.Method, request.URL.Path
		got.auth = request.Header.Get("Authorization")
		got.session = request.Header.Get(llm.SessionHeader) + "|" + request.Header.Get("x-opencode-session")
		raw, _ := io.ReadAll(request.Body)
		_ = json.Unmarshal(raw, &got.body)
		w.Header().Set("Content-Type", "application/json")
		_, _ = io.WriteString(w, `{"id":"reply"}`)
	})
	_, call := serve(t, settings.LLMProvider{
		Name: "provider", APIURL: provider.URL + "/v1", APIKey: "key-p",
	})

	payload := `{"model":"provider/up/model","messages":[{"role":"user","content":"hi"}],"stream":true}`
	response := call(http.MethodPost, "/v1/chat/completions", strings.NewReader(payload), map[string]string{
		llm.SessionHeader: "session-1",
	})
	defer response.Body.Close()
	raw, _ := io.ReadAll(response.Body)

	if response.StatusCode != http.StatusOK || string(raw) != `{"id":"reply"}` {
		t.Fatalf("status = %d, body = %s", response.StatusCode, raw)
	}
	if got.method != http.MethodPost || got.path != "/v1/chat/completions" {
		t.Fatalf("provider got %s %s", got.method, got.path)
	}
	if got.auth != "Bearer key-p" {
		t.Fatalf("authorization = %q", got.auth)
	}
	if got.session != "|" {
		t.Fatalf("session headers = %q", got.session)
	}
	if got.body["model"] != "up/model" {
		t.Fatalf("model = %v", got.body["model"])
	}
	if got.body["stream"] != true {
		t.Fatalf("stream = %v", got.body["stream"])
	}
}

func TestGatewaySendsOpenCodeGoItsSessionAndUserAgent(t *testing.T) {
	var header http.Header
	provider := modelsProvider(t, func(w http.ResponseWriter, request *http.Request) {
		header = request.Header.Clone()
		_, _ = io.WriteString(w, `{}`)
	})
	_, call := serve(t, settings.LLMProvider{
		Name: "oc", Type: settings.ProviderOpenCodeGo, APIURL: provider.URL + "/v1", APIKey: "key",
	})

	response := call(http.MethodPost, "/v1/chat/completions", strings.NewReader(`{"model":"oc/model"}`), map[string]string{
		llm.SessionHeader: "session-2",
	})
	response.Body.Close()
	if header.Get("x-opencode-session") != "session-2" || header.Get(llm.SessionHeader) != "" {
		t.Fatalf("session headers = %q, %q", header.Get("x-opencode-session"), header.Get(llm.SessionHeader))
	}
	if header.Get("Authorization") != "Bearer key" || header.Get("User-Agent") != "capri" {
		t.Fatalf("authorization = %q, user agent = %q", header.Get("Authorization"), header.Get("User-Agent"))
	}
}

func TestGatewaySendsAnthropicItsKeyAndVersion(t *testing.T) {
	var header http.Header
	provider := modelsProvider(t, func(w http.ResponseWriter, request *http.Request) {
		header = request.Header.Clone()
		_, _ = io.WriteString(w, `{}`)
	})
	_, call := serve(t, settings.LLMProvider{
		Name: "claude", Type: settings.ProviderAnthropic, APIURL: provider.URL + "/v1", APIKey: "sk-ant",
	})

	response := call(http.MethodPost, "/v1/chat/completions", strings.NewReader(`{"model":"claude/claude-opus-5-5"}`), map[string]string{
		llm.SessionHeader: "session-3",
	})
	response.Body.Close()
	if header.Get("x-api-key") != "sk-ant" || header.Get("anthropic-version") != AnthropicVersion {
		t.Fatalf("x-api-key = %q, anthropic-version = %q", header.Get("x-api-key"), header.Get("anthropic-version"))
	}
	// Neither the gateway's own token nor the session reaches Anthropic
	if header.Get("Authorization") != "" || header.Get("x-opencode-session") != "" || header.Get(llm.SessionHeader) != "" {
		t.Fatalf("headers = %v", header)
	}
}

func TestGatewayListsEveryAnthropicModelWithItsWindow(t *testing.T) {
	var query, key string
	provider := modelsProvider(t, func(w http.ResponseWriter, request *http.Request) {
		if request.URL.Path != "/v1/models" {
			http.NotFound(w, request)
			return
		}
		query, key = request.URL.RawQuery, request.Header.Get("x-api-key")
		_, _ = io.WriteString(w, `{"data":[{"id":"claude-opus-5-5","type":"model","max_input_tokens":1000000}],"has_more":false}`)
	})
	_, call := serve(t, settings.LLMProvider{
		Name: "claude", Type: settings.ProviderAnthropic, APIURL: provider.URL + "/v1", APIKey: "sk-ant",
	})

	response := call(http.MethodGet, "/v1/models", nil, nil)
	defer response.Body.Close()
	var models llm.GatewayModels
	if err := json.NewDecoder(response.Body).Decode(&models); err != nil {
		t.Fatal(err)
	}
	if query != "limit=1000" || key != "sk-ant" {
		t.Fatalf("query = %q, x-api-key = %q", query, key)
	}
	if len(models.Data) != 1 || models.Data[0].ID != "claude/claude-opus-5-5" || models.Data[0].ContextLength != 1000000 {
		t.Fatalf("models = %+v", models)
	}
}

func TestGatewayAnswersWhyAModelCannotBeRouted(t *testing.T) {
	_, call := serve(t, settings.LLMProvider{Name: "provider", APIURL: "http://127.0.0.1:9/v1", APIKey: "key"})

	for _, test := range []struct {
		model  string
		status int
		want   string
	}{
		{"plain", http.StatusBadRequest, "has no provider"},
		{"missing/model", http.StatusNotFound, `no LLM provider is named "missing"`},
	} {
		response := call(http.MethodPost, "/v1/chat/completions",
			strings.NewReader(`{"model":"`+test.model+`"}`), nil)
		raw, _ := io.ReadAll(response.Body)
		response.Body.Close()
		if response.StatusCode != test.status {
			t.Fatalf("%q: status = %d, want %d: %s", test.model, response.StatusCode, test.status, raw)
		}
		var body struct {
			Error struct {
				Message string `json:"message"`
			} `json:"error"`
		}
		if err := json.Unmarshal(raw, &body); err != nil {
			t.Fatalf("%q: %v: %s", test.model, err, raw)
		}
		if !strings.Contains(body.Error.Message, test.want) {
			t.Fatalf("%q: message = %q, want it to contain %q", test.model, body.Error.Message, test.want)
		}
	}
}

func TestGatewayStreamsRepliesUnbuffered(t *testing.T) {
	release := make(chan struct{})
	provider := modelsProvider(t, func(w http.ResponseWriter, request *http.Request) {
		w.Header().Set("Content-Type", "text/event-stream")
		w.WriteHeader(http.StatusOK)
		_, _ = io.WriteString(w, "first\n")
		w.(http.Flusher).Flush()
		<-release
		_, _ = io.WriteString(w, "second\n")
	})
	_, call := serve(t, settings.LLMProvider{Name: "provider", APIURL: provider.URL + "/v1", APIKey: "key"})

	response := call(http.MethodPost, "/v1/chat/completions",
		strings.NewReader(`{"model":"provider/model","stream":true}`), nil)
	defer response.Body.Close()
	reader := bufio.NewReader(response.Body)

	first := make(chan string, 1)
	go func() {
		line, _ := reader.ReadString('\n')
		first <- line
	}()
	select {
	case line := <-first:
		if line != "first\n" {
			close(release)
			t.Fatalf("first line = %q", line)
		}
	case <-time.After(3 * time.Second):
		close(release)
		t.Fatal("the first chunk waited for the whole reply")
	}

	close(release)
	rest, err := io.ReadAll(reader)
	if err != nil {
		t.Fatal(err)
	}
	if string(rest) != "second\n" {
		t.Fatalf("rest = %q", rest)
	}
}

func TestGatewayAnswersInOpenAIsErrorShape(t *testing.T) {
	_, call := serve(t)

	response := call(http.MethodPost, "/v1/chat/completions", strings.NewReader(`not json`), nil)
	defer response.Body.Close()
	var body map[string]struct {
		Message string `json:"message"`
	}
	if err := json.NewDecoder(response.Body).Decode(&body); err != nil {
		t.Fatal(err)
	}
	if response.StatusCode != http.StatusBadRequest || body["error"].Message == "" {
		t.Fatalf("status = %d, body = %+v", response.StatusCode, body)
	}
}

func TestGatewayRejectsARequestWithoutAModel(t *testing.T) {
	_, call := serve(t, settings.LLMProvider{Name: "provider", APIURL: "http://127.0.0.1:9/v1", APIKey: "key"})

	for _, payload := range []string{`{}`, `{"model":""}`, `{"model":5}`} {
		response := call(http.MethodPost, "/v1/chat/completions", bytes.NewBufferString(payload), nil)
		response.Body.Close()
		if response.StatusCode != http.StatusBadRequest {
			t.Fatalf("%s: status = %d", payload, response.StatusCode)
		}
	}
}
