package chats

import (
	"context"
	"crypto/sha256"
	"errors"
	"fmt"
	"log/slog"
	"regexp"
	"strings"
	"sync"
	"time"

	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/agent/tools"
	"github.com/danangan/capri/backend-go/pkg/agent_secret"
	"github.com/danangan/capri/backend-go/pkg/api_integration"
	"github.com/danangan/capri/backend-go/pkg/db"
	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/sandbox"
	"github.com/danangan/capri/backend-go/pkg/security"
	"github.com/danangan/capri/backend-go/pkg/settings"
	"github.com/danangan/capri/backend-go/pkg/skills"
	"github.com/danangan/capri/backend-go/pkg/tasks"
)

// How long a chat's agent, and its sandbox, are kept after it was last used
const agentTTL = time.Hour
const sweepInterval = time.Minute
const interruptedMessage = "The app stopped before this reply finished"

type ChatBusyError struct{}

func (e *ChatBusyError) Error() string { return "Wait for the current reply to finish" }

type ChatNotFoundError struct{}

func (e *ChatNotFoundError) Error() string { return "Chat not found" }

type CachedAgent struct {
	Agent    *agent.ChatAgent
	Checksum string
	// Of what the agent was built with that can change
	UsedAt time.Time
}

type replyState struct {
	Message string
	Steps   []string
	Saved   bool
}

// ChatService runs chats. A reply runs in the request, with the
// chat's agent. Agents are kept for agentTTL after their last reply, then retired,
// which stops their sandbox.
type confirmationState struct {
	chatID string
	answer chan bool
}

type ChatService struct {
	ChatStore             *ChatStore
	UserConfigStore       *settings.UserConfigStore
	GitHelper             agent.GitHelper
	ApiIntegrationService *api_integration.ApiIntegrationService
	AgentSecretService    *agent_secret.AgentSecretService
	SkillStore            *skills.SkillStore
	// TaskService backs the tools that create, edit and read tasks. A chat has none
	// without it.
	TaskService      *tasks.TaskService
	GetContextWindow func(string) int
	// GetEndpoint is the LLM gateway the agents call
	GetEndpoint func() (llm.Endpoint, error)
	Debug       bool

	lock    sync.Mutex
	busy    map[string]bool
	replies map[string]*replyState
	// stops has a channel per reply in progress, closed when its chat is deleted
	stops         map[string]chan struct{}
	agents        map[string]*CachedAgent
	confirmations map[string]*confirmationState
	closed        chan struct{}
	once          sync.Once
}

func NewChatService(
	chatStore *ChatStore,
	userConfigStore *settings.UserConfigStore,
	gitHelper agent.GitHelper,
	apiIntegrationService *api_integration.ApiIntegrationService,
	agentSecretService *agent_secret.AgentSecretService,
	skillStore *skills.SkillStore,
	taskService *tasks.TaskService,
	getContextWindow func(string) int,
	debug bool,
) *ChatService {
	service := &ChatService{
		ChatStore: chatStore, UserConfigStore: userConfigStore,
		GitHelper: gitHelper, ApiIntegrationService: apiIntegrationService, AgentSecretService: agentSecretService,
		SkillStore: skillStore, TaskService: taskService,
		GetContextWindow: getContextWindow, Debug: debug,
		busy: map[string]bool{}, replies: map[string]*replyState{}, stops: map[string]chan struct{}{},
		agents: map[string]*CachedAgent{}, confirmations: map[string]*confirmationState{}, closed: make(chan struct{}),
	}
	go service.sweep()
	return service
}

// Close retires all agents.
func (s *ChatService) Close() {
	s.once.Do(func() { close(s.closed) })
	s.lock.Lock()
	agents := make([]*agent.ChatAgent, 0, len(s.agents))
	for _, cached := range s.agents {
		agents = append(agents, cached.Agent)
	}
	s.agents = map[string]*CachedAgent{}
	s.lock.Unlock()
	retire(agents)
}

// Interrupt saves the replies in progress as interrupted, for when the API stops.
func (s *ChatService) Interrupt() {
	s.lock.Lock()
	replies := map[string]*replyState{}
	for chatID, reply := range s.replies {
		if !reply.Saved {
			reply.Saved = true
			replies[chatID] = reply
		}
	}
	s.lock.Unlock()
	for chatID, reply := range replies {
		slog.Info("The reply was interrupted", "chat", chatID)
		if err := s.ChatStore.AddFailedReply(chatID, reply.Message, interruptedMessage, reply.Steps, ReplyInterrupted); err != nil {
			slog.Error("Could not save the reply", "chat", chatID, "err", err)
		}
	}
}

// HasActiveReply reports whether any chat reply is in progress.
func (s *ChatService) HasActiveReply() bool {
	s.lock.Lock()
	defer s.lock.Unlock()
	return len(s.busy) > 0
}

// CreateChat creates the chat and replies to the message.
func (s *ChatService) CreateChat(ctx context.Context, chat NewChat) (<-chan map[string]any, error) {
	chatID, err := s.ChatStore.CreateChat(chat.Message, chat.Repos, chat.BaseBranch, chat.Model)
	if err != nil {
		return nil, err
	}
	return s.Reply(ctx, chatID, chat.Message)
}

// Reply streams the reply as OpenAI chat.completion.chunk maps with the chat's ID added.
// A step in a delta is a tool call. The reply is saved, and the title written, before
// the end. It returns ChatNotFoundError or ChatBusyError before the first chunk.
func (s *ChatService) Reply(ctx context.Context, chatID, message string) (<-chan map[string]any, error) {
	chatContext, err := s.ChatStore.GetContext(ctx, chatID)
	if err != nil {
		return nil, err
	}
	if chatContext == nil {
		return nil, &ChatNotFoundError{}
	}

	s.lock.Lock()
	if s.busy[chatID] {
		s.lock.Unlock()
		return nil, &ChatBusyError{}
	}
	s.busy[chatID] = true
	reply := &replyState{Message: message}
	s.replies[chatID] = reply
	stop := make(chan struct{})
	s.stops[chatID] = stop
	s.lock.Unlock()

	events := make(chan map[string]any, 64)
	go func() {
		defer close(events)
		defer func() {
			s.lock.Lock()
			delete(s.busy, chatID)
			delete(s.replies, chatID)
			delete(s.stops, chatID)
			var agents []*agent.ChatAgent
			deleted := stopped(stop)
			if deleted {
				// The reply may have started an agent after DeleteChat retired the last one
				agents = s.popAgentLocked(chatID)
			}
			s.lock.Unlock()
			if deleted {
				retire(agents)
				deleteSandbox(chatID)
			}
		}()
		s.stream(ctx, chatContext, reply, stop, events)
	}()
	return events, nil
}

func (s *ChatService) stream(
	ctx context.Context,
	chatContext *ChatContext,
	reply *replyState,
	stop <-chan struct{},
	events chan<- map[string]any,
) {
	completionID := "chatcmpl-" + strings.ReplaceAll(db.UUID(), "-", "")
	chunk := func(delta map[string]any, finishReason any) map[string]any {
		return map[string]any{
			"id": completionID, "object": "chat.completion.chunk", "created": time.Now().Unix(),
			"model": chatContext.Model, "chat_id": chatContext.ChatID,
			"choices": []map[string]any{{"index": 0, "delta": delta, "finish_reason": finishReason}},
		}
	}
	send := func(event map[string]any) bool {
		select {
		case events <- event:
			return true
		case <-ctx.Done():
			return false
		}
	}

	if !send(chunk(map[string]any{"role": "assistant", "content": ""}, nil)) {
		s.fail(chatContext, reply.Message, "The reply was stopped", reply.Steps)
		return
	}

	messages := make([]llm.ChatMessage, 0, len(chatContext.History)+len(chatContext.NewMessages)+1)
	messages = append(messages, chatContext.History...)
	for _, message := range chatContext.NewMessages {
		messages = append(messages, toMessage(message))
	}
	messages = append(messages, llm.ChatMessage{Role: "user", Content: reply.Message})

	interrupted := map[string]any{"chat_id": chatContext.ChatID, "error": map[string]any{"message": interruptedMessage}}
	replyContext, cancel := context.WithCancel(ctx)
	defer cancel()
	// The chat was deleted: stop the agent at its next step
	go func() {
		select {
		case <-stop:
			cancel()
		case <-replyContext.Done():
		}
	}()
	if stopped(stop) {
		return
	}

	agentInstance, err := s.getAgent(chatContext)
	if err != nil {
		s.failAndReport(chatContext, reply, err.Error(), events)
		return
	}
	// The confirm callback is per reply: it sends the prompt to this stream and waits.
	agentInstance.SetConfirm(s.makeConfirm(chatContext.ChatID, events, stop, replyContext))
	defer agentInstance.SetConfirm(nil)
	defer s.cancelConfirmationsForChat(chatContext.ChatID)

	onToken := func(text string) {
		if s.isSaved(reply) {
			cancel()
			return
		}
		select {
		case events <- chunk(map[string]any{"content": text}, nil):
		case <-replyContext.Done():
		}
	}
	onStep := func(description string) {
		if s.isSaved(reply) {
			cancel()
			return
		}
		reply.Steps = append(reply.Steps, description)
		select {
		case events <- chunk(map[string]any{"step": description}, nil):
		case <-replyContext.Done():
		}
	}

	before := agentInstance.Tokens()
	result, runErr := agentInstance.Reply(replyContext, messages, onToken, onStep, nil)
	// Also when it failed, since the calls it made were still paid for
	used := agentInstance.Tokens().Since(before)
	s.addUsage(chatContext.ChatID, used.InputTokens, used.OutputTokens, used.ContextTokens)
	if s.isSaved(reply) {
		select {
		case events <- interrupted:
		case <-ctx.Done():
		}
		return
	}
	if runErr != nil {
		if ctx.Err() != nil {
			// The client disconnected
			if s.claim(reply) {
				s.fail(chatContext, reply.Message, "The reply was stopped", reply.Steps)
			}
			return
		}
		slog.Warn("The chat failed to reply", "chat", chatContext.ChatID, "err", runErr)
		message := security.Redact(runErr.Error())
		if message == "" {
			message = "The reply failed"
		}
		if s.claim(reply) {
			s.fail(chatContext, reply.Message, message, reply.Steps)
			select {
			case events <- map[string]any{"chat_id": chatContext.ChatID, "error": map[string]any{"message": message}}:
			case <-ctx.Done():
			}
		} else {
			select {
			case events <- interrupted:
			case <-ctx.Done():
			}
		}
		return
	}
	if !s.claim(reply) {
		select {
		case events <- interrupted:
		case <-ctx.Done():
		}
		return
	}
	content := ""
	if len(result) > 0 {
		content = result[len(result)-1].Content
	}
	if err := s.ChatStore.AddReply(chatContext.ChatID, reply.Message, content, reply.Steps, result); err != nil {
		slog.Error("Could not save the reply", "chat", chatContext.ChatID, "err", err)
	}
	select {
	case events <- chunk(map[string]any{}, "stop"):
	case <-ctx.Done():
		return
	}
	if len(chatContext.History) == 0 {
		first := reply.Message
		for _, message := range chatContext.NewMessages {
			if message.Role == "user" {
				first = message.Content
				break
			}
		}
		s.writeTitle(agentInstance, chatContext, first, content)
	}
}

func (s *ChatService) failAndReport(chatContext *ChatContext, reply *replyState, message string, events chan<- map[string]any) {
	message = security.Redact(message)
	if message == "" {
		message = "The reply failed"
	}
	if s.claim(reply) {
		s.fail(chatContext, reply.Message, message, reply.Steps)
		events <- map[string]any{"chat_id": chatContext.ChatID, "error": map[string]any{"message": message}}
	} else {
		events <- map[string]any{"chat_id": chatContext.ChatID, "error": map[string]any{"message": interruptedMessage}}
	}
}

// Confirm resolves a pending tool confirmation. It returns false if there is none.
func (s *ChatService) Confirm(chatID, confirmationID string, confirmed bool) bool {
	s.lock.Lock()
	pending := s.confirmations[confirmationID]
	if pending == nil || pending.chatID != chatID {
		s.lock.Unlock()
		return false
	}
	delete(s.confirmations, confirmationID)
	s.lock.Unlock()
	select {
	case pending.answer <- confirmed:
	default:
	}
	return true
}

// cancelConfirmationsForChat cancels pending confirmations for a chat.
func (s *ChatService) cancelConfirmationsForChat(chatID string) {
	s.lock.Lock()
	var answers []chan bool
	for id, pending := range s.confirmations {
		if pending.chatID == chatID {
			answers = append(answers, pending.answer)
			delete(s.confirmations, id)
		}
	}
	s.lock.Unlock()
	for _, answer := range answers {
		select {
		case answer <- false:
		default:
		}
	}
}

func (s *ChatService) makeConfirm(chatID string, events chan<- map[string]any, stop <-chan struct{}, ctx context.Context) func(context.Context, llm.ToolCall, map[string]any) (bool, error) {
	return func(callCtx context.Context, call llm.ToolCall, args map[string]any) (bool, error) {
		id := db.UUID()
		answer := make(chan bool, 1)
		s.lock.Lock()
		s.confirmations[id] = &confirmationState{chatID: chatID, answer: answer}
		s.lock.Unlock()
		// emit
		event := map[string]any{
			"chat_id": chatID,
			"choices": []map[string]any{{"index": 0, "delta": map[string]any{
				"confirmation": map[string]any{
					"id":   id,
					"tool": call.Name,
					"args": args,
				},
			}, "finish_reason": nil}},
		}
		select {
		case events <- event:
		case <-ctx.Done():
			s.cancelConfirmation(id)
			return false, ctx.Err()
		case <-stop:
			s.cancelConfirmation(id)
			return false, fmt.Errorf("The reply was stopped")
		}
		select {
		case confirmed := <-answer:
			return confirmed, nil
		case <-ctx.Done():
			s.cancelConfirmation(id)
			return false, ctx.Err()
		case <-stop:
			s.cancelConfirmation(id)
			return false, fmt.Errorf("The reply was stopped")
		case <-callCtx.Done():
			s.cancelConfirmation(id)
			return false, callCtx.Err()
		}
	}
}

func (s *ChatService) cancelConfirmation(id string) {
	s.lock.Lock()
	pending := s.confirmations[id]
	delete(s.confirmations, id)
	s.lock.Unlock()
	if pending != nil {
		select {
		case pending.answer <- false:
		default:
		}
	}
}

func (s *ChatService) getAgent(chatContext *ChatContext) (*agent.ChatAgent, error) {
	if s.GetEndpoint == nil {
		return nil, errors.New("the chat service has no LLM gateway")
	}
	endpoint, err := s.GetEndpoint()
	if err != nil {
		return nil, err
	}
	contextWindow := s.GetContextWindow(chatContext.Model)
	checksum := checksum(chatContext, endpoint, contextWindow, s.UserConfigStore.SignatureIDs())

	var expired []*agent.ChatAgent
	var cached *CachedAgent
	s.lock.Lock()
	expired = s.popExpiredLocked()
	cached = s.agents[chatContext.ChatID]
	if cached != nil && (cached.Checksum != checksum || cached.UsedAt.Before(time.Now().Add(-agentTTL))) {
		expired = append(expired, s.agents[chatContext.ChatID].Agent)
		delete(s.agents, chatContext.ChatID)
		cached = nil
	}
	s.lock.Unlock()
	retire(expired)

	if cached == nil {
		integrations, err := s.ApiIntegrationService.ListForAgent()
		if err != nil {
			return nil, err
		}
		skillList, err := s.SkillStore.ListSkills()
		if err != nil {
			return nil, err
		}
		sandboxProvider, err := sandboxProviderFor(s.UserConfigStore)
		if err != nil {
			return nil, err
		}
		secrets, err := s.agentSecrets()
		if err != nil {
			return nil, err
		}
		secretMetas, err := s.agentSecretMetas()
		if err != nil {
			return nil, err
		}
		chatModel := llm.NewOpenAIChat(endpoint.URL, endpoint.Token, chatContext.Model)
		repos := chatContext.Repos
		if len(repos) == 0 && chatContext.Repo != nil {
			repos = []string{*chatContext.Repo}
		}
		var taskTools *tasks.TaskTools
		var taskDiscovery *tasks.TaskDiscoveryTools
		if s.TaskService != nil {
			taskTools = &tasks.TaskTools{TaskService: s.TaskService}
			taskDiscovery = &tasks.TaskDiscoveryTools{TaskService: s.TaskService}
		}
		agentTools := tools.CreateChatTools(chatModel, contextWindow, integrations, skillList, secretMetas, taskTools, taskDiscovery)
		chatAgent := agent.NewChatAgent(
			chatContext.ChatID, repos, chatContext.BaseBranch, chatContext.Model,
			agent.ChatAgentConfig{ContextWindow: contextWindow, Endpoint: endpoint, Debug: s.Debug},
			s.GitHelper, sandboxProvider, agentTools, integrations, skillList,
			"https://github.com", "https://api.github.com", secrets, secretMetas,
			s.UserConfigStore.SignatureIDs(),
		)
		cached = &CachedAgent{Agent: chatAgent, Checksum: checksum, UsedAt: time.Now()}
	}
	s.lock.Lock()
	cached.UsedAt = time.Now()
	s.agents[chatContext.ChatID] = cached
	s.lock.Unlock()
	return cached.Agent, nil
}

func (s *ChatService) ListChats(ctx context.Context, limit, offset int, search string, hasRepo *bool, pinned *bool) (db.Page[ChatSummary], error) {
	return s.ChatStore.ListChats(ctx, limit, offset, search, hasRepo, pinned)
}

func (s *ChatService) GetChat(ctx context.Context, chatID string) (*Chat, error) {
	chat, err := s.ChatStore.GetChat(ctx, chatID)
	if chat != nil && s.GetContextWindow != nil {
		chat.ContextWindow = s.GetContextWindow(chat.Model)
	}
	return chat, err
}

func (s *ChatService) addUsage(chatID string, inputTokens, outputTokens, contextTokens int) {
	if inputTokens == 0 && outputTokens == 0 && contextTokens == 0 {
		return
	}
	if err := s.ChatStore.AddUsage(chatID, inputTokens, outputTokens, contextTokens); err != nil {
		slog.Error("Could not save the token usage", "chat", chatID, "err", err)
	}
}

func (s *ChatService) UpdateModel(ctx context.Context, chatID, model string) (*Chat, error) {
	changed, err := s.ChatStore.UpdateModel(chatID, model)
	if err != nil || !changed {
		return nil, err
	}
	return s.GetChat(ctx, chatID)
}

func (s *ChatService) UpdateRepos(ctx context.Context, chatID string, repos ChatRepos) (*Chat, error) {
	changed, err := s.ChatStore.UpdateRepos(chatID, repos.Repos, repos.BaseBranch)
	if err != nil || !changed {
		return nil, err
	}
	return s.GetChat(ctx, chatID)
}

func (s *ChatService) RenameChat(ctx context.Context, chatID, title string) (*Chat, error) {
	changed, err := s.ChatStore.RenameChat(chatID, title)
	if err != nil || !changed {
		return nil, err
	}
	return s.GetChat(ctx, chatID)
}

func (s *ChatService) SetPinned(ctx context.Context, chatID string, pinned bool) (*Chat, error) {
	changed, err := s.ChatStore.SetPinned(chatID, pinned)
	if err != nil || !changed {
		return nil, err
	}
	return s.GetChat(ctx, chatID)
}

// DeleteChat returns false if the chat doesn't exist. It deletes the chat's sandbox: its
// VM and workspace folder. A reply in progress stops without being saved, and deletes
// the sandbox once it has, so its commands aren't using it.
func (s *ChatService) DeleteChat(chatID string) (bool, error) {
	s.lock.Lock()
	stop := s.stops[chatID]
	// Not closed yet: the chat can be deleted again before the reply has ended
	if stop != nil && !stopped(stop) {
		// So neither the reply nor Interrupt saves it into the deleted chat
		s.replies[chatID].Saved = true
		close(stop)
	}
	agents := s.popAgentLocked(chatID)
	s.lock.Unlock()
	s.cancelConfirmationsForChat(chatID)
	retire(agents)
	deleted, err := s.ChatStore.DeleteChat(chatID)
	if err != nil {
		return false, err
	}
	if deleted && stop == nil {
		// Also without a cached agent, whose VM a crash may have left running
		deleteSandbox(chatID)
	}
	return deleted, nil
}

// stopped reports whether the reply's stop channel was closed.
func stopped(stop <-chan struct{}) bool {
	select {
	case <-stop:
		return true
	default:
		return false
	}
}

func (s *ChatService) claim(reply *replyState) bool {
	s.lock.Lock()
	defer s.lock.Unlock()
	claimed := !reply.Saved
	reply.Saved = true
	return claimed
}

func (s *ChatService) isSaved(reply *replyState) bool {
	s.lock.Lock()
	defer s.lock.Unlock()
	return reply.Saved
}

func (s *ChatService) fail(chatContext *ChatContext, message, errorText string, steps []string) {
	s.lock.Lock()
	agents := s.popAgentLocked(chatContext.ChatID)
	s.lock.Unlock()
	retire(agents)
	if err := s.ChatStore.AddFailedReply(chatContext.ChatID, message, errorText, steps, ReplyFailed); err != nil {
		slog.Error("Could not save the failed reply", "chat", chatContext.ChatID, "err", err)
	}
}

func (s *ChatService) writeTitle(chatAgent *agent.ChatAgent, chatContext *ChatContext, message, content string) {
	title, usage, err := chatAgent.WriteTitle(message, content)
	s.addUsage(chatContext.ChatID, usage.InputTokens, usage.OutputTokens, 0)
	if err != nil {
		slog.Warn("Couldn't write a title", "chat", chatContext.ChatID, "err", security.Redact(err.Error()))
		return
	}
	title = cleanTitle(title)
	if title != "" {
		_, _ = s.ChatStore.ReplaceTitle(chatContext.ChatID, defaultTitle(message), title)
	}
}

func (s *ChatService) sweep() {
	ticker := time.NewTicker(sweepInterval)
	defer ticker.Stop()
	for {
		select {
		case <-s.closed:
			return
		case <-ticker.C:
			s.lock.Lock()
			expired := s.popExpiredLocked()
			s.lock.Unlock()
			retire(expired)
		}
	}
}

// popExpiredLocked leaves those of chats that are replying. Hold the lock.
func (s *ChatService) popExpiredLocked() []*agent.ChatAgent {
	cutoff := time.Now().Add(-agentTTL)
	var expired []*agent.ChatAgent
	for chatID, cached := range s.agents {
		if cached.UsedAt.Before(cutoff) && !s.busy[chatID] {
			expired = append(expired, cached.Agent)
			delete(s.agents, chatID)
		}
	}
	return expired
}

func (s *ChatService) popAgentLocked(chatID string) []*agent.ChatAgent {
	if cached := s.agents[chatID]; cached != nil {
		delete(s.agents, chatID)
		return []*agent.ChatAgent{cached.Agent}
	}
	return nil
}

func checksum(chatContext *ChatContext, endpoint llm.Endpoint, contextWindow int, signatureIDs bool) string {
	tokenHash := fmt.Sprintf("%x", sha256.Sum256([]byte(endpoint.Token)))
	parts := []string{chatContext.ChatID, chatContext.Model, endpoint.URL, tokenHash}
	parts = append(parts, chatContext.Repos...)
	if chatContext.BaseBranch != nil {
		parts = append(parts, *chatContext.BaseBranch)
	} else {
		parts = append(parts, "")
	}
	parts = append(parts, fmt.Sprint(contextWindow), fmt.Sprint(signatureIDs))
	digest := sha256.Sum256([]byte(strings.Join(parts, "\x00")))
	return fmt.Sprintf("%x", digest)
}

func retire(agents []*agent.ChatAgent) {
	// Outside the lock, since stopping a sandbox takes a while
	for _, chatAgent := range agents {
		chatAgent.Close()
	}
}

func toMessage(message llm.ChatMessage) llm.ChatMessage {
	if message.Role == "user" {
		return llm.ChatMessage{Role: "user", Content: message.Content}
	}
	return llm.ChatMessage{
		Role:    "assistant",
		Content: fmt.Sprintf("[My reply failed: %s. Anything I did before that, such as changing files, may still be there.]", message.Content),
	}
}

var titlePrefix = regexp.MustCompile(`(?i)^\s*title\s*:`)
var titleJunk = regexp.MustCompile(`["“”` + "`" + `*#]`)

func cleanTitle(text string) string {
	line := ""
	for _, candidate := range strings.Split(text, "\n") {
		if strings.TrimSpace(candidate) != "" {
			line = candidate
			break
		}
	}
	line = titlePrefix.ReplaceAllString(line, "")
	line = titleJunk.ReplaceAllString(line, "")
	line = strings.TrimSpace(strings.Trim(strings.TrimSpace(line), "'‘’"))
	runes := []rune(line)
	if len(runes) > MaxTitleChars {
		line = string(runes[:MaxTitleChars])
	}
	return strings.TrimSpace(line)
}

// agentSecrets is what the sandbox's commands find in the environment, as of now, so a
// new reply gets the secrets the user has changed since.
func (s *ChatService) agentSecrets() ([]agent.SecretEnv, error) {
	if s.AgentSecretService == nil {
		return nil, nil
	}
	return s.AgentSecretService.Environment()
}

// agentSecretMetas describes saved secrets (name/description only) for the agent's
// list_secrets tool, with whether each is set in this run's environment.
func (s *ChatService) agentSecretMetas() ([]agent.SecretMeta, error) {
	if s.AgentSecretService == nil {
		return nil, nil
	}
	rows, err := s.AgentSecretService.ListSecrets()
	if err != nil {
		return nil, err
	}
	env, err := s.AgentSecretService.Environment()
	if err != nil {
		return nil, err
	}
	set := map[string]bool{}
	for _, secret := range env {
		set[secret.Name] = true
	}
	metas := make([]agent.SecretMeta, 0, len(rows))
	for _, row := range rows {
		metas = append(metas, agent.SecretMeta{Name: row.Name, Description: row.Description, SetInEnv: set[row.Name]})
	}
	return metas, nil
}

func sandboxProviderFor(store *settings.UserConfigStore) (agent.SandboxProvider, error) {
	return sandbox.CreateSandboxProvider(store)
}

func deleteSandbox(id string) {
	sandbox.DeleteSandbox(id)
}
