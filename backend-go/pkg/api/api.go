package api

import (
	"context"
	"errors"
	"log/slog"
	"net"
	"net/http"
	"os"
	"os/signal"
	"regexp"
	"strconv"
	"strings"
	"syscall"
	"time"

	"github.com/danangan/capri/backend-go/pkg/agent_secret"
	"github.com/danangan/capri/backend-go/pkg/api/router"
	"github.com/danangan/capri/backend-go/pkg/api_integration"
	"github.com/danangan/capri/backend-go/pkg/chats"
	"github.com/danangan/capri/backend-go/pkg/config"
	"github.com/danangan/capri/backend-go/pkg/db"
	"github.com/danangan/capri/backend-go/pkg/git"
	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/settings"
	"github.com/danangan/capri/backend-go/pkg/skills"
	"github.com/danangan/capri/backend-go/pkg/tasks"
	"github.com/danangan/capri/backend-go/pkg/usage"
	"github.com/gin-gonic/gin"
)

const shutdownTimeoutSeconds = 5

type App struct {
	Handler     http.Handler
	ChatService *chats.ChatService
	TaskService *tasks.TaskService
}

// CreateApp is the API's handler, with every router.
func CreateApp(configuration config.Config, apiToken string) (*App, error) {
	database := configuration.DatabasePath
	userConfigStore, err := settings.OpenUserConfigStore(database)
	if err != nil {
		return nil, err
	}
	getEndpoint := func() (llm.Endpoint, error) { return llm.LoadEndpoint(database) }
	llmClient := llm.NewLLMClient(
		getEndpoint,
		func() bool { return len(userConfigStore.GetProviders()) > 0 },
		func() string {
			if model := userConfigStore.Get().Agent.DefaultModel; model != nil {
				return *model
			}
			return ""
		},
	)
	cipher, err := settings.OpenCipher(database)
	if err != nil {
		return nil, err
	}
	integrationStore, err := api_integration.NewApiIntegrationStore(database, cipher)
	if err != nil {
		return nil, err
	}
	integrationService := api_integration.NewApiIntegrationService(integrationStore)
	agentSecretStore, err := agent_secret.NewAgentSecretStore(database, cipher)
	if err != nil {
		return nil, err
	}
	agentSecretService := agent_secret.NewAgentSecretService(agentSecretStore)
	skillStore, err := skills.NewSkillStore(database)
	if err != nil {
		return nil, err
	}
	github := git.NewGitHubHelper(userConfigStore.GetGitHub, configuration.GitHubAuthorName, configuration.GitHubAuthorEmail)
	contextWindows := llm.NewContextWindowResolver(
		getEndpoint,
		func() map[string]int { return userConfigStore.Get().Agent.ContextWindows },
	)
	skillService := skills.NewSkillService(skillStore)
	// Skill files may have changed while the app was closed
	go func() {
		if _, err := skillService.Rescan(); err != nil {
			slog.Error("Could not index the skill folders", "err", err)
		}
	}()

	taskStore, err := tasks.NewTaskStore(database)
	if err != nil {
		return nil, err
	}
	runStore, err := tasks.NewRunStore(database)
	if err != nil {
		return nil, err
	}
	taskService := tasks.NewTaskService(taskStore, runStore)
	taskService.ContextWindow = contextWindows.Get

	// A chat sets tasks up too, through the agent's create_task and edit_task tools
	chatStore, err := chats.NewChatStore(database)
	if err != nil {
		return nil, err
	}
	chatService := chats.NewChatService(
		chatStore, userConfigStore, github, integrationService, agentSecretService, skillStore,
		taskService, contextWindows.Get, configuration.Debug,
	)
	chatService.GetEndpoint = getEndpoint

	usageStore, err := usage.NewStore(database)
	if err != nil {
		return nil, err
	}
	usageCache, err := db.NewCacheStore(database)
	if err != nil {
		return nil, err
	}
	usageService := usage.NewUsageService(usageStore)
	usageService.Cache = usageCache
	taskService.Cache = usageCache

	engine := router.New(BearerTokenCheck(apiToken))
	engine.Use(HostAndCORSCheck(configuration))
	router.AddHealthRoutes(engine, getEndpoint)

	protected := engine.Group("", BearerTokenCheck(apiToken))
	router.AddChatRoutes(protected, chatService)
	router.AddConfigRoutes(protected, settings.NewSettingsService(userConfigStore))
	router.AddApiIntegrationRoutes(protected, integrationService)
	router.AddAgentSecretRoutes(protected, agentSecretService)
	router.AddSkillRoutes(protected, skillService)
	router.AddTaskRoutes(protected, taskService)
	router.AddUsageRoutes(protected, usageService)
	router.AddModelRoutes(protected, llmClient, contextWindows)
	router.AddRepositoryRoutes(protected, github)
	router.AddPinnedRoutes(protected, chatStore, taskStore)
	router.AddStatusRoutes(protected, chatService, taskService)

	return &App{Handler: engine, ChatService: chatService, TaskService: taskService}, nil
}

// HostAndCORSCheck rejects hosts that aren't allowed and answers CORS preflights.
func HostAndCORSCheck(configuration config.Config) gin.HandlerFunc {
	originPattern, _ := regexp.Compile(configuration.CORSOriginRegex)
	return func(c *gin.Context) {
		host := c.Request.Host
		if hostname, _, err := net.SplitHostPort(host); err == nil {
			host = hostname
		}
		allowed := false
		for _, candidate := range configuration.AllowedHosts {
			if strings.EqualFold(candidate, host) {
				allowed = true
			}
		}
		if !allowed {
			router.WriteError(c, http.StatusBadRequest, "Invalid host header")
			return
		}

		origin := c.GetHeader("Origin")
		if origin != "" && originPattern != nil && originPattern.MatchString(origin) {
			c.Header("Access-Control-Allow-Origin", origin)
			c.Header("Access-Control-Allow-Methods", "*")
			c.Header("Access-Control-Allow-Headers", "*")
		}
		if c.Request.Method == http.MethodOptions && origin != "" {
			c.AbortWithStatus(http.StatusNoContent)
		}
	}
}

// Run starts the API. It stops on SIGTERM or SIGINT, waiting this long for open
// requests, such as streams.
func Run() int {
	// Registered first, so quitting while the API starts still stops it cleanly
	signals := make(chan os.Signal, 1)
	signal.Notify(signals, syscall.SIGTERM, syscall.SIGINT)
	defer signal.Stop(signals)

	apiToken, err := TakeToken()
	if err != nil {
		slog.Error("Could not read the API token", "err", err)
		return 1
	}
	configuration := config.Load()
	needsUpgrade, err := db.NeedsUpgrade(configuration.DatabasePath)
	if err != nil {
		slog.Error("Could not check the database", "err", err)
		return 1
	}
	if needsUpgrade {
		slog.Error("The database is from an older version. Run `capri db migrate` first.")
		return 1
	}
	app, err := CreateApp(configuration, apiToken)
	if err != nil {
		slog.Error("Could not start the API", "err", err)
		return 1
	}
	server := &http.Server{
		Addr:              net.JoinHostPort(configuration.Host, itoa(configuration.Port)),
		Handler:           app.Handler,
		ReadHeaderTimeout: 10 * time.Second,
	}
	serverErrors := make(chan error, 1)
	go func() {
		serverErrors <- server.ListenAndServe()
	}()

	// A reload in development, Ctrl-C or a crash kills the app without its shutdown, so
	// the API stops itself instead of staying behind with the database open.
	go watchApp()
	select {
	case err := <-serverErrors:
		if err != nil && !errors.Is(err, http.ErrServerClosed) {
			slog.Error("The API stopped", "err", err)
			return 1
		}
	case sig := <-signals:
		slog.Info("Stopping the API", "signal", sig.String())
		// Replies in progress are saved as interrupted first, since they may not end in
		// time
		app.ChatService.Interrupt()
		shutdownContext, cancel := context.WithTimeout(context.Background(), shutdownTimeoutSeconds*time.Second)
		defer cancel()
		_ = server.Shutdown(shutdownContext)
	}
	app.ChatService.Close()
	return 0
}

// watchApp stops the API when the app that started it exits. The app gives it its PID,
// since an abrupt end skips the app's own shutdown of its sidecars.
func watchApp() {
	pid, err := strconv.Atoi(os.Getenv("CAPRI_APP_PID"))
	if err != nil || pid <= 0 {
		return
	}
	ticker := time.NewTicker(2 * time.Second)
	defer ticker.Stop()
	for range ticker.C {
		if err := syscall.Kill(pid, 0); errors.Is(err, syscall.ESRCH) {
			slog.Info("The app exited, so the API stops", "pid", pid)
			_ = syscall.Kill(os.Getpid(), syscall.SIGTERM)
			return
		}
	}
}

func itoa(value int) string {
	if value == 0 {
		return "0"
	}
	digits := ""
	for value > 0 {
		digits = string(rune('0'+value%10)) + digits
		value /= 10
	}
	return digits
}
