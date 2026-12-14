package llm_gateway

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httputil"
	"net/url"
	"strconv"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/settings"
)

const maxRequestBytes = 64 << 20

// proxy sends the request to the model's provider, streaming the answer back.
func (g *Gateway) proxy(w http.ResponseWriter, request *http.Request) {
	body, err := io.ReadAll(io.LimitReader(request.Body, maxRequestBytes+1))
	if err != nil {
		writeError(w, http.StatusBadRequest, "could not read the request: "+err.Error())
		return
	}
	if len(body) > maxRequestBytes {
		writeError(w, http.StatusRequestEntityTooLarge, "the request is too large")
		return
	}
	var fields map[string]json.RawMessage
	if err := json.Unmarshal(body, &fields); err != nil {
		writeError(w, http.StatusBadRequest, "the request must be a JSON object with a model")
		return
	}
	var model string
	if err := json.Unmarshal(fields["model"], &model); err != nil || model == "" {
		writeError(w, http.StatusBadRequest, "the request must be a JSON object with a model")
		return
	}
	provider, upstream, status, message := g.route(model)
	if status != 0 {
		writeError(w, status, message)
		return
	}
	fields["model"], _ = json.Marshal(upstream)
	body, err = json.Marshal(fields)
	if err != nil {
		writeError(w, http.StatusInternalServerError, err.Error())
		return
	}
	target, err := url.Parse(strings.TrimRight(provider.APIURL, "/"))
	if err != nil {
		writeError(w, http.StatusBadGateway, "the provider's API URL is invalid")
		return
	}

	session := request.Header.Get(llm.SessionHeader)
	proxy := &httputil.ReverseProxy{
		Rewrite: func(out *httputil.ProxyRequest) {
			out.Out.URL.Scheme = target.Scheme
			out.Out.URL.Host = target.Host
			out.Out.URL.Path = target.Path + strings.TrimPrefix(request.URL.Path, "/v1")
			out.Out.URL.RawPath = ""
			out.Out.Host = target.Host
			out.Out.Body = io.NopCloser(bytes.NewReader(body))
			out.Out.ContentLength = int64(len(body))
			out.Out.Header.Set("Content-Length", strconv.Itoa(len(body)))
			out.Out.Header.Set("Authorization", "Bearer "+provider.APIKey)
			out.Out.Header.Del(llm.SessionHeader)
			if session != "" && strings.Contains(strings.ToLower(provider.APIURL), "opencode") {
				out.Out.Header.Set("x-opencode-session", session)
			}
		},
		// Streams each chunk as it arrives
		FlushInterval: -1,
		ErrorHandler: func(w http.ResponseWriter, _ *http.Request, err error) {
			writeError(w, http.StatusBadGateway, fmt.Sprintf("could not reach the %s provider: %v", provider.Name, err))
		},
	}
	proxy.ServeHTTP(w, request)
}

// route finds the model's provider. A status other than 0 is the error to answer with.
func (g *Gateway) route(model string) (settings.LLMProvider, string, int, string) {
	name, upstream, ok := settings.SplitModel(model)
	if !ok {
		return settings.LLMProvider{}, "", http.StatusBadRequest,
			fmt.Sprintf("the model %q has no provider. Pick a model again, which gives it one", model)
	}
	provider, ok := settings.FindProvider(g.GetProviders(), name)
	if !ok {
		return settings.LLMProvider{}, "", http.StatusNotFound,
			fmt.Sprintf("no LLM provider is named %q. Add it in Settings, or pick another model", name)
	}
	return provider, upstream, 0, ""
}
