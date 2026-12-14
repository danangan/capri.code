package worker

import (
	"context"
	"fmt"
	"log/slog"
	"os"
	"os/signal"
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"time"

	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/agent/tools"
	"github.com/danangan/capri/backend-go/pkg/agent_secret"
	"github.com/danangan/capri/backend-go/pkg/api_integration"
	"github.com/danangan/capri/backend-go/pkg/config"
	"github.com/danangan/capri/backend-go/pkg/db"
	"github.com/danangan/capri/backend-go/pkg/git"
	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/sandbox"
	"github.com/danangan/capri/backend-go/pkg/security"
	"github.com/danangan/capri/backend-go/pkg/settings"
	"github.com/danangan/capri/backend-go/pkg/skills"
	"github.com/danangan/capri/backend-go/pkg/tasks"
)

// How often it looks for due and pending tasks when it's idle
const scanSeconds = 60
const stopCheckSeconds = 1

// Worker does due and pending runs at the same time, up to the user's limit, each in a
// goroutine. One worker at a time.
type Worker struct {
	TaskService    *tasks.TaskService
	Config         config.Config
	DiscardSandbox func(string)
	// Stops a run's VM while keeping it, for a run that will continue.
	StopSandbox func(string)

	stopping atomic.Bool
	// A run in progress, and the cancel of its context
	current   map[string]context.CancelFunc
	currentMu sync.Mutex
	// Gets an item when a run ends, so another one can start at once
	ended chan struct{}
}

func NewWorker(taskService *tasks.TaskService, configuration config.Config) *Worker {
	return &Worker{
		TaskService: taskService, Config: configuration,
		DiscardSandbox: func(id string) { sandbox.DiscardSandbox(id) },
		StopSandbox:    func(id string) { sandbox.StopSandbox(id) },
		current:        map[string]context.CancelFunc{},
		ended:          make(chan struct{}, 1),
	}
}

// MaxConcurrentRuns is how many runs the worker does at once, from the latest settings.
func (w *Worker) MaxConcurrentRuns() int {
	configuration, err := settings.OpenUserConfigStore(w.Config.DatabasePath)
	if err != nil {
		slog.Warn("Could not read the run limit, so the worker does one run at a time", "err", err)
		return settings.DefaultMaxConcurrentRuns
	}
	runs := configuration.Get().Worker.MaxConcurrentRuns
	if !settings.ValidMaxConcurrentRuns(runs) {
		return settings.DefaultMaxConcurrentRuns
	}
	return runs
}

// Start returns once stopped. Ctrl-C lets the current run finish. SIGTERM interrupts it,
// and it continues when a worker starts again.
func (w *Worker) Start() error {
	signals := make(chan os.Signal, 1)
	signal.Notify(signals, syscall.SIGINT, syscall.SIGTERM)
	defer signal.Stop(signals)
	go func() {
		for sig := range signals {
			if sig == syscall.SIGTERM {
				slog.Info("Interrupting the runs in progress, so they continue when a worker starts again")
				w.terminate()
			} else {
				slog.Info("Waiting for the runs in progress to finish")
				w.Stop()
			}
		}
	}()

	unlock, acquired := ProcessLock(strings.TrimSuffix(w.Config.DatabasePath, ".db")+".worker.lock", func() bool {
		return w.stopping.Load()
	})
	if !acquired {
		return nil
	}
	defer unlock()
	// Stopping while it waited for the lock, or while it recovered the runs
	if w.stopping.Load() {
		return nil
	}
	if err := w.recoverRuns(); err != nil {
		return err
	}
	if w.stopping.Load() {
		return nil
	}

	done := make(chan struct{})
	go func() {
		defer close(done)
		w.runTasks()
	}()
	slog.Info("Worker ready")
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

// Stop ends the worker after the runs in progress, so they finish instead of being
// interrupted. Ctrl-C does the same.
func (w *Worker) Stop() {
	w.stopping.Store(true)
}

// DoRun stops at the agent's next step if the run is cancelled or passes its timeout. A
// command or LLM call that's running finishes first. A continued run gets its whole
// timeout again.
func (w *Worker) DoRun(run *tasks.RunDTO) {
	ctx, cancel := w.track(run.ID)
	defer w.untrack(run.ID, cancel)
	w.doRun(ctx, cancel, run)
}

// track counts the run as in progress before it does anything, so the next scan counts
// it and stopping the worker cancels it.
func (w *Worker) track(runID string) (context.Context, context.CancelFunc) {
	ctx, cancel := context.WithCancel(context.Background())
	w.currentMu.Lock()
	w.current[runID] = cancel
	w.currentMu.Unlock()
	return ctx, cancel
}

func (w *Worker) untrack(runID string, cancel context.CancelFunc) {
	w.currentMu.Lock()
	delete(w.current, runID)
	w.currentMu.Unlock()
	cancel()
	// So runTasks starts another task at once, instead of at its next scan
	select {
	case w.ended <- struct{}{}:
	default:
	}
}

// Running is how many runs are in progress.
func (w *Worker) Running() int {
	w.currentMu.Lock()
	defer w.currentMu.Unlock()
	return len(w.current)
}

func (w *Worker) doRun(ctx context.Context, cancel context.CancelFunc, run *tasks.RunDTO) {
	deadline := time.Now().Add(time.Duration(run.TimeoutMinutes) * time.Minute)
	var stoppedBy *tasks.RunStatus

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
			var saved agent.TokenUsage
			result, runErr = taskAgent.Start(ctx, isStopping,
				func(history []llm.ChatMessage) {
					w.saveHistory(run.ID, history)
					w.saveUsage(run.ID, taskAgent, &saved)
				},
				func(entry map[string]any) {
					w.addLog(run.ID, entry)
					if content, ok := entry["content"].(string); ok {
						result = content
					}
				},
			)
			// Such as a model call that failed after the last step
			w.saveUsage(run.ID, taskAgent, &saved)
		}
	}

	// The worker stopped during it. The next worker continues it.
	if w.stopping.Load() && stoppedBy == nil && ctx.Err() != nil {
		return
	}
	status := tasks.RunSuccess
	if runErr != nil {
		slog.Warn("Run failed", "run", run.ID, "task", run.TaskID, "err", runErr)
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
		slog.Error("Could not finish the run", "run", run.ID, "err", err)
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
	endpoint, err := llm.LoadEndpoint(path)
	if err != nil {
		return nil, err
	}
	contextWindow := llm.NewContextWindowResolver(
		func() (llm.Endpoint, error) { return endpoint, nil },
		func() map[string]int { return userConfigStore.Get().Agent.ContextWindows },
	).Get(*run.Model)
	sandboxProvider, err := sandbox.CreateSandboxProvider(userConfigStore)
	if err != nil {
		return nil, err
	}
	secretStore, err := agent_secret.NewAgentSecretStore(path, cipher)
	if err != nil {
		return nil, err
	}
	secretService := agent_secret.NewAgentSecretService(secretStore)
	secrets, err := secretService.Environment()
	if err != nil {
		return nil, err
	}
	secretRows, err := secretService.ListSecrets()
	if err != nil {
		return nil, err
	}
	set := map[string]bool{}
	for _, secret := range secrets {
		set[secret.Name] = true
	}
	secretMetas := make([]agent.SecretMeta, 0, len(secretRows))
	for _, row := range secretRows {
		secretMetas = append(secretMetas, agent.SecretMeta{Name: row.Name, Description: row.Description, SetInEnv: set[row.Name]})
	}
	skillStore, err := skills.NewSkillStore(path)
	if err != nil {
		return nil, err
	}
	skillList, err := skillStore.ListSkills()
	if err != nil {
		return nil, err
	}
	chatModel := llm.NewOpenAIChat(endpoint.URL, endpoint.Token, *run.Model)
	agentTools := tools.CreateTaskTools(
		chatModel, contextWindow, integrations, skillList, secretMetas,
		&tasks.RunContextTools{TaskService: w.TaskService, RunID: run.ID},
		&tasks.TaskDiscoveryTools{TaskService: w.TaskService},
	)
	gitHelper := git.NewGitHubHelper(userConfigStore.GetGitHub, w.Config.GitHubAuthorName, w.Config.GitHubAuthorEmail)
	return agent.NewTaskAgent(
		// The run's ID is the sandbox's, since each run needs an empty folder and its own VM
		run.TaskID, run.ID, *run.Model, run.Repos, run.Instruction, endpoint, contextWindow,
		gitHelper, sandboxProvider, run.SystemPrompt, w.Config.Debug,
		"https://github.com", "https://api.github.com", integrations, skillList,
		run.History, agentTools, secrets, secretMetas, userConfigStore.SignatureIDs(),
	), nil
}

func (w *Worker) terminate() {
	w.currentMu.Lock()
	ids := make([]string, 0, len(w.current))
	cancels := make([]context.CancelFunc, 0, len(w.current))
	for runID, cancel := range w.current {
		ids = append(ids, runID)
		if cancel != nil {
			cancels = append(cancels, cancel)
		}
	}
	w.currentMu.Unlock()
	for _, runID := range ids {
		if err := w.TaskService.InterruptRun(runID); err != nil {
			slog.Error("Could not mark the run as interrupted", "run", runID, "err", err)
		}
	}
	for _, cancel := range cancels {
		cancel()
	}
	w.stopping.Store(true)
}

func (w *Worker) recoverRuns() error {
	ids, err := w.TaskService.ListUnfinishedRuns()
	if err != nil {
		return err
	}
	// Their sandboxes are stopped before they continue or end, keeping their files for
	// the run to continue with. The cleanup worker deletes them if it doesn't.
	for _, id := range ids {
		if w.stopping.Load() {
			return nil
		}
		slog.Info("Run was interrupted", "run", id)
		func() {
			defer func() {
				if recovered := recover(); recovered != nil {
					slog.Error("Failed to stop the run's sandbox", "run", id, "panic", recovered)
				}
			}()
			w.StopSandbox(id)
		}()
	}
	return w.TaskService.RecoverRuns(w.Config.MaxInterruptions)
}

// runTasks starts runs until the limit, then starts another as each one ends. It returns
// once the runs in progress have, when the worker is stopping, so what they leave behind
// is cleaned up before the process exits.
func (w *Worker) runTasks() {
	var active sync.WaitGroup
	// The runs in progress finish before a stop, so none is left half done
	defer func() {
		if w.Running() > 0 {
			active.Wait()
		}
	}()
	for !w.stopping.Load() {
		if w.Running() >= w.MaxConcurrentRuns() {
			// A run ends, freeing a slot, or the scan looks again for a new task
			w.waitUntil(time.Now().Add(scanSeconds*time.Second), w.ended)
			continue
		}
		run, err := w.TaskService.StartNextRun()
		if err != nil {
			// Otherwise, this goroutine would stop and no task would run again
			slog.Error("Could not start the next run", "err", err)
			run = nil
		}
		if run != nil {
			ctx, cancel := w.track(run.ID)
			active.Add(1)
			go func() {
				defer active.Done()
				defer w.untrack(run.ID, cancel)
				w.doRun(ctx, cancel, run)
			}()
			continue
		}
		// Nothing else is ready. A new task waits for the next scan, or for a run to end
		w.waitUntil(time.Now().Add(scanSeconds*time.Second), w.ended)
	}
}

// waitUntil waits for until, the worker stopping, or a value on freed.
func (w *Worker) waitUntil(until time.Time, freed chan struct{}) {
	timeout := time.NewTimer(time.Until(until))
	defer timeout.Stop()
	check := time.NewTicker(stopCheckSeconds * time.Second)
	defer check.Stop()
	for !w.stopping.Load() {
		select {
		case <-freed:
			return
		case <-check.C:
		case <-timeout.C:
			return
		}
	}
}

func (w *Worker) saveHistory(runID string, history []llm.ChatMessage) {
	if err := w.TaskService.SaveHistory(runID, history); err != nil {
		// Only needed if it's interrupted, so it shouldn't fail the run
		slog.Error("Could not save the run's messages", "run", runID, "err", err)
	}
}

// saveUsage adds what the agent used since saved, so a continued run adds to it.
func (w *Worker) saveUsage(runID string, taskAgent *agent.TaskAgent, saved *agent.TokenUsage) {
	current := taskAgent.Tokens()
	used := current.Since(*saved)
	if used.InputTokens == 0 && used.OutputTokens == 0 && used.ContextTokens == saved.ContextTokens {
		return
	}
	if err := w.TaskService.AddUsage(runID, used.InputTokens, used.OutputTokens, used.ContextTokens); err != nil {
		// Only for display, so it shouldn't fail the run
		slog.Error("Could not save the run's token usage", "run", runID, "err", err)
		return
	}
	*saved = current
}

func (w *Worker) addLog(runID string, entry map[string]any) {
	if err := w.TaskService.AddLog(runID, entry); err != nil {
		// Logs are only for investigation, so they shouldn't fail the run
		slog.Error("Could not save a log of the run", "run", runID, "err", err)
	}
}

// Run starts the worker with the app's database.
func Run() int {
	configuration := config.Load()
	dbPath := configuration.DatabasePath
	if needsUpgrade, err := db.NeedsUpgrade(dbPath); err != nil {
		slog.Error("Could not check the database", "err", err)
		return 1
	} else if needsUpgrade {
		fmt.Fprintln(os.Stderr, "The database is from an older version. Run `main db migrate` first.")
		return 1
	}
	taskStore, err := tasks.NewTaskStore(dbPath)
	if err != nil {
		slog.Error("Could not open the database", "err", err)
		return 1
	}
	runStore, err := tasks.NewRunStore(dbPath)
	if err != nil {
		slog.Error("Could not open the database", "err", err)
		return 1
	}
	if err := NewWorker(tasks.NewTaskService(taskStore, runStore), configuration).Start(); err != nil {
		slog.Error("Worker stopped", "err", err)
		return 1
	}
	return 0
}
