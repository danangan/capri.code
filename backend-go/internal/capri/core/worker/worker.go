package worker

import (
	"context"
	"fmt"
	"log"
	"os"
	"os/signal"
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"time"

	"github.com/danangrahma/capri-backend-go/internal/capri/core"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/agent"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/agent/tools"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/api_integration"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/config"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/db"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/git"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/sandbox"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/security"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/settings"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/skills"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/tasks"
)

// How often it looks for due and pending tasks when it's idle
const scanSeconds = 60
const stopCheckSeconds = 1

// More than this, and the run fails instead of continuing, such as one that makes the
// worker crash
const maxInterruptions = 3

// Worker does due and pending runs one at a time, in a goroutine. One worker at a time.
type Worker struct {
	TaskService    *tasks.TaskService
	Config         config.Config
	DiscardSandbox func(string)

	stopping  atomic.Bool
	current   string
	currentMu sync.Mutex
	cancel    context.CancelFunc
}

func NewWorker(taskService *tasks.TaskService, configuration config.Config) *Worker {
	return &Worker{
		TaskService: taskService, Config: configuration,
		DiscardSandbox: func(id string) { sandbox.DiscardSandbox(id) },
	}
}

// Start returns once stopped. Ctrl-C lets the current run finish. SIGTERM interrupts it,
// and it continues when a worker starts again.
func (w *Worker) Start() error {
	unlock, acquired := ProcessLock(strings.TrimSuffix(w.Config.DatabasePath, ".db")+".worker.lock", func() bool {
		return w.stopping.Load()
	})
	if !acquired {
		return nil
	}
	defer unlock()
	if err := w.recoverRuns(); err != nil {
		return err
	}
	w.stopping.Store(false)

	signals := make(chan os.Signal, 1)
	signal.Notify(signals, syscall.SIGINT, syscall.SIGTERM)
	defer signal.Stop(signals)
	go func() {
		for sig := range signals {
			if sig == syscall.SIGTERM {
				w.terminate()
			} else {
				w.stopping.Store(true)
			}
		}
	}()

	done := make(chan struct{})
	go func() {
		defer close(done)
		w.runTasks()
	}()
	log.Println("Worker ready")
	ticker := time.NewTicker(stopCheckSeconds * time.Second)
	defer ticker.Stop()
	for !w.stopping.Load() {
		select {
		case <-done:
			return nil
		case <-ticker.C:
		}
	}
	<-done
	return nil
}

// DoRun stops at the agent's next step if the run is cancelled or passes its timeout. A
// command or LLM call that's running finishes first. A continued run gets its whole
// timeout again.
func (w *Worker) DoRun(run *tasks.RunDTO) {
	w.currentMu.Lock()
	w.current = run.ID
	w.currentMu.Unlock()
	defer func() {
		w.currentMu.Lock()
		w.current = ""
		w.currentMu.Unlock()
	}()
	w.doRun(run)
}

func (w *Worker) doRun(run *tasks.RunDTO) {
	deadline := time.Now().Add(time.Duration(run.TimeoutMinutes) * time.Minute)
	var stoppedBy *tasks.RunStatus

	ctx, cancel := context.WithCancel(context.Background())
	w.currentMu.Lock()
	w.cancel = cancel
	w.currentMu.Unlock()
	defer func() {
		w.currentMu.Lock()
		w.cancel = nil
		w.currentMu.Unlock()
		cancel()
	}()

	isStopping := func() bool {
		if time.Now().After(deadline) {
			status := tasks.RunFailed
			stoppedBy = &status
			cancel()
		} else if w.TaskService.IsCancelling(run.ID) {
			status := tasks.RunCancelled
			stoppedBy = &status
			cancel()
		}
		return stoppedBy != nil
	}

	result := ""
	var runErr error
	if run.Model == nil || *run.Model == "" {
		// Tasks saved before a model was required
		runErr = fmt.Errorf("Choose a model for this task, then run it again")
	} else {
		taskAgent, err := w.createAgent(run)
		if err != nil {
			runErr = err
		} else {
			if ctx.Err() != nil {
				return
			}
			result, runErr = taskAgent.Start(ctx, isStopping,
				func(history []core.ChatMessage) { w.saveHistory(run.ID, history) },
				func(entry map[string]any) {
					w.addLog(run.ID, entry)
					if content, ok := entry["content"].(string); ok {
						result = content
					}
				},
			)
		}
	}

	// The worker stopped during it. The next worker continues it.
	if w.stopping.Load() && stoppedBy == nil && ctx.Err() != nil {
		return
	}
	status := tasks.RunSuccess
	if runErr != nil {
		log.Printf("Run %s failed: %v", run.ID, runErr)
		status = tasks.RunFailed
		result = security.Redact(runErr.Error())
	} else {
		result = security.Redact(result)
	}
	var resultPtr *string = &result
	if stoppedBy != nil {
		if *stoppedBy == tasks.RunCancelled {
			status = tasks.RunCancelled
			resultPtr = nil
		} else {
			status = tasks.RunFailed
			message := fmt.Sprintf("Stopped after the %g-minute timeout. You can change it in the task's advanced settings.", float64(run.TimeoutMinutes))
			resultPtr = &message
		}
	}
	if err := w.TaskService.FinishRun(run.ID, status, resultPtr); err != nil {
		log.Printf("Could not finish run %s: %v", run.ID, err)
	}
}

// createAgent uses the latest settings.
func (w *Worker) createAgent(run *tasks.RunDTO) (*agent.TaskAgent, error) {
	if run.Model == nil {
		return nil, fmt.Errorf("Choose a model for this task, then run it again")
	}
	path := w.Config.DatabasePath
	userConfigStore, err := settings.OpenUserConfigStore(path)
	if err != nil {
		return nil, err
	}
	cipher, err := settings.OpenCipher(path)
	if err != nil {
		return nil, err
	}
	integrationStore, err := api_integration.NewApiIntegrationStore(path, cipher)
	if err != nil {
		return nil, err
	}
	integrations, err := api_integration.NewApiIntegrationService(integrationStore).ListForAgent()
	if err != nil {
		return nil, err
	}
	llm, err := userConfigStore.GetLLM()
	if err != nil {
		return nil, err
	}
	contextWindow := core.NewContextWindowResolver(
		userConfigStore.GetLLM,
		func() map[string]int { return userConfigStore.Get().Agent.ContextWindows },
	).Get(*run.Model)
	sandboxProvider, err := sandbox.CreateSandboxProvider(userConfigStore)
	if err != nil {
		return nil, err
	}
	skillStore, err := skills.NewSkillStore(path)
	if err != nil {
		return nil, err
	}
	skillList, err := skillStore.ListEnabled()
	if err != nil {
		return nil, err
	}
	chatModel := core.NewOpenAIChat(llm.APIURL, llm.APIKey, *run.Model)
	agentTools := tools.CreateTools(chatModel, contextWindow, integrations, skillList)
	gitHelper := git.NewGitHubHelper(userConfigStore.GetGitHub, w.Config.GitHubAuthorName, w.Config.GitHubAuthorEmail)
	return agent.NewTaskAgent(
		// Not the task's ID, since each run needs an empty folder and its own VM
		run.ID, *run.Model, run.Repos, run.Instruction, llm, contextWindow,
		gitHelper, sandboxProvider, run.SystemPrompt, w.Config.Debug,
		"https://github.com", "https://api.github.com", integrations, skillList,
		run.History, agentTools,
	), nil
}

func (w *Worker) terminate() {
	w.currentMu.Lock()
	runID := w.current
	cancel := w.cancel
	w.currentMu.Unlock()
	if runID != "" {
		if err := w.TaskService.InterruptRun(runID); err != nil {
			log.Printf("Could not mark run %s as interrupted: %v", runID, err)
		}
	}
	if cancel != nil {
		cancel()
	}
	w.stopping.Store(true)
}

func (w *Worker) recoverRuns() error {
	ids, err := w.TaskService.ListUnfinishedRuns()
	if err != nil {
		return err
	}
	// Their sandboxes are deleted before they continue or end. Otherwise, if this worker
	// stops in between, the next one wouldn't know about them.
	for _, id := range ids {
		log.Printf("Run %s was interrupted", id)
		func() {
			defer func() {
				if recovered := recover(); recovered != nil {
					log.Printf("Failed to delete the sandbox of run %s: %v", id, recovered)
				}
			}()
			w.DiscardSandbox(id)
		}()
	}
	return w.TaskService.RecoverRuns(maxInterruptions)
}

func (w *Worker) runTasks() {
	for !w.stopping.Load() {
		run, err := w.TaskService.StartNextRun()
		if err != nil {
			// Otherwise, this goroutine would stop and no task would run again
			log.Printf("Could not start the next run: %v", err)
			run = nil
		}
		if run != nil {
			w.DoRun(run)
			continue
		}
		nextScan := time.Now().Add(scanSeconds * time.Second)
		for !w.stopping.Load() && time.Now().Before(nextScan) {
			time.Sleep(stopCheckSeconds * time.Second)
		}
	}
}

func (w *Worker) saveHistory(runID string, history []core.ChatMessage) {
	if err := w.TaskService.SaveHistory(runID, history); err != nil {
		// Only needed if it's interrupted, so it shouldn't fail the run
		log.Printf("Could not save the messages of run %s: %v", runID, err)
	}
}

func (w *Worker) addLog(runID string, entry map[string]any) {
	if err := w.TaskService.AddLog(runID, entry); err != nil {
		// Logs are only for investigation, so they shouldn't fail the run
		log.Printf("Could not save a log of run %s: %v", runID, err)
	}
}

// Run starts the worker with the app's database.
func Run() int {
	configuration := config.Load()
	dbPath := configuration.DatabasePath
	if needsUpgrade, err := db.NeedsUpgrade(dbPath); err != nil {
		log.Printf("Could not check the database: %v", err)
		return 1
	} else if needsUpgrade {
		fmt.Fprintln(os.Stderr, "The database is from an older version. Run `main db migrate` first.")
		return 1
	}
	taskStore, err := tasks.NewTaskStore(dbPath)
	if err != nil {
		log.Printf("Could not open the database: %v", err)
		return 1
	}
	runStore, err := tasks.NewRunStore(dbPath)
	if err != nil {
		log.Printf("Could not open the database: %v", err)
		return 1
	}
	if err := NewWorker(tasks.NewTaskService(taskStore, runStore), configuration).Start(); err != nil {
		log.Printf("Worker stopped: %v", err)
		return 1
	}
	return 0
}
