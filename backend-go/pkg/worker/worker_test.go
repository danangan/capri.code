package worker

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"sync"
	"testing"
	"time"

	"github.com/danangan/capri/backend-go/pkg/config"
	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/settings"
	"github.com/danangan/capri/backend-go/pkg/tasks"
)

// slowLLM is an OpenAI-compatible server that holds each reply for hold, and counts how
// many requests it's answering at once.
func slowLLM(hold time.Duration) (*httptest.Server, func() int) {
	var mu sync.Mutex
	inFlight, most := 0, 0
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, request *http.Request) {
		if request.URL.Path != "/v1/chat/completions" {
			w.Header().Set("Content-Type", "application/json")
			_, _ = io.WriteString(w, `{"object":"list","data":[{"id":"test-model","object":"model","max_model_len":32768}]}`)
			return
		}
		mu.Lock()
		inFlight++
		if inFlight > most {
			most = inFlight
		}
		mu.Unlock()
		time.Sleep(hold)
		mu.Lock()
		inFlight--
		mu.Unlock()
		w.Header().Set("Content-Type", "application/json")
		body := map[string]any{
			"id": "chatcmpl-test", "created": 1, "model": "test-model", "object": "chat.completion",
			"choices": []map[string]any{{
				"index": 0, "finish_reason": "stop",
				"message": map[string]any{"role": "assistant", "content": "Done"},
			}},
			"usage": map[string]int{"prompt_tokens": 10, "completion_tokens": 5},
		}
		_ = json.NewEncoder(w).Encode(body)
	}))
	return server, func() int {
		mu.Lock()
		defer mu.Unlock()
		return most
	}
}

// startWorker makes the app's database and the tasks a test runs, then starts the worker.
func startWorker(t *testing.T, runs int, limit int) (*Worker, *tasks.TaskService, func() int) {
	t.Helper()
	server, most := slowLLM(300 * time.Millisecond)
	t.Cleanup(server.Close)

	path := filepath.Join(t.TempDir(), "worker", "test.db")
	userConfigStore, err := settings.OpenUserConfigStore(path)
	if err != nil {
		t.Fatal(err)
	}
	// The stub stands in for the gateway, which passes requests on unchanged
	if err := llm.SaveEndpoint(path, llm.Endpoint{URL: server.URL + "/v1", Token: "sk-test"}); err != nil {
		t.Fatal(err)
	}
	if err := userConfigStore.SaveSandbox(settings.SandboxConfig{Enabled: false}); err != nil {
		t.Fatal(err)
	}
	if err := userConfigStore.SaveWorker(settings.WorkerConfig{MaxConcurrentRuns: limit}); err != nil {
		t.Fatal(err)
	}

	taskStore, err := tasks.NewTaskStore(path)
	if err != nil {
		t.Fatal(err)
	}
	runStore, err := tasks.NewRunStore(path)
	if err != nil {
		t.Fatal(err)
	}
	service := tasks.NewTaskService(taskStore, runStore)
	model := "test-model"
	for i := range runs {
		if _, err := service.CreateTask(tasks.TaskDTO{
			Instruction: fmt.Sprintf("Say hello %d", i), Model: &model, TimeoutMinutes: 5,
		}); err != nil {
			t.Fatal(err)
		}
	}

	configuration := config.Config{
		DataDir:      t.TempDir(),
		DatabasePath: path,
		Debug:        false,
	}
	return NewWorker(service, configuration), service, most
}

func TestWorkerDoesOneRunAtATimeByDefault(t *testing.T) {
	w, service, most := startWorker(t, 3, settings.DefaultMaxConcurrentRuns)
	done := make(chan struct{})
	go func() {
		defer close(done)
		w.runTasks()
	}()
	waitForStatus(t, service, 3, tasks.TaskSuccess)
	w.Stop()
	<-done
	if got := most(); got != 1 {
		t.Errorf("%d runs at once, want 1", got)
	}
}

func TestWorkerRunsUpToTheLimitAtOnce(t *testing.T) {
	w, service, most := startWorker(t, 4, 3)
	done := make(chan struct{})
	go func() {
		defer close(done)
		w.runTasks()
	}()
	waitForStatus(t, service, 4, tasks.TaskSuccess)
	w.Stop()
	<-done
	// Three start together, and the fourth once one of them ends
	if got := most(); got != 3 {
		t.Errorf("%d runs at once, want 3", got)
	}
}

// waitForStatus waits until count tasks have the status, then stops the worker.
func waitForStatus(t *testing.T, service *tasks.TaskService, count int, status tasks.TaskStatus) {
	t.Helper()
	deadline := time.Now().Add(30 * time.Second)
	for time.Now().Before(deadline) {
		page, err := service.ListTasks(context.Background(), 100, 0, "", nil, nil, nil)
		if err != nil {
			t.Fatal(err)
		}
		done := 0
		for _, task := range page.Items {
			if task.Status != nil && *task.Status == status {
				done++
			}
		}
		if done == count {
			return
		}
		time.Sleep(50 * time.Millisecond)
	}
	t.Fatalf("not every task reached %s in time", status)
}
