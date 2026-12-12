package agent

import (
	"context"
	"encoding/json"
	"fmt"
	"strings"

	"github.com/tmc/langchaingo/agents"
	"github.com/tmc/langchaingo/chains"
	"github.com/tmc/langchaingo/schema"
	lctools "github.com/tmc/langchaingo/tools"

	"github.com/danangan/capri/backend-go/pkg/llm"
	"github.com/danangan/capri/backend-go/pkg/security"
)

// The agent loop, which chats and tasks share. langchaingo's executor runs the steps; its
// Plan is the model call, and its tools are the bindings below.

// The current loop has no step limit: a task stops at its timeout, a chat when the user
// stops it. langchaingo's executor needs one, so it's high enough not to matter.
const maxSteps = 1 << 30

// unknownToolName is never advertised. It stands in for a name the model made up, so the
// executor answers that call too and the conversation stays valid.
const unknownToolName = "capri_unknown_tool"

type Agent struct {
	Model         *llm.OpenAIChat
	SystemPrompt  string
	Tools         []ToolBinding
	ContextWindow int
	// Task agents keep the first message, the task, verbatim when summarizing.
	KeepFirst bool
	Context   *AgentContext
	Debug     bool
	// Since the agent was made. One call at a time, so it needs no lock.
	Tokens TokenUsage
	// Confirm asks the user before a tool that needs confirmation runs. It returns true
	// to run it, or false to skip it. When nil, such tools run.
	Confirm func(ctx context.Context, call llm.ToolCall, args map[string]any) (bool, error)
}

// Run streams the model's text through onToken and each tool call through onStep, then
// returns the conversation with the replies added. onMessages is called after each
// message the model or a tool adds.
func (a *Agent) Run(
	ctx context.Context,
	messages []llm.ChatMessage,
	onToken func(string),
	onStep func(string),
	onMessages func([]llm.ChatMessage),
) ([]llm.ChatMessage, error) {
	state := &runState{
		agent: a, messages: messages,
		onToken: onToken, onStep: onStep, onMessages: onMessages,
		ids: map[string][]string{},
	}
	planner := &planner{state: state}
	planner.tools = make([]lctools.Tool, 0, len(a.Tools)+1)
	for i := range a.Tools {
		planner.tools = append(planner.tools, &commandTool{state: state, binding: &a.Tools[i]})
	}
	planner.tools = append(planner.tools, &unknownTool{state: state})
	executor := agents.NewExecutor(planner, agents.WithMaxIterations(maxSteps))
	_, err := executor.Call(ctx, map[string]any{"input": ""})
	return state.messages, err
}

// runState is the conversation the planner and the tools add to. langchaingo's executor
// passes the same steps to Plan, but the messages are what the app saves and shows.
type runState struct {
	agent      *Agent
	messages   []llm.ChatMessage
	onToken    func(string)
	onStep     func(string)
	onMessages func([]llm.ChatMessage)
	// The tool call IDs the model gave, by name, in the order the executor calls them.
	ids map[string][]string
	// The calls to tools that don't exist, which unknownTool answers in order.
	unknown  []llm.ToolCall
	maxChars int
}

func (s *runState) nextID(name string) string {
	ids := s.ids[name]
	if len(ids) == 0 {
		return ""
	}
	s.ids[name] = ids[1:]
	return ids[0]
}

// planner implements langchaingo's Agent: one model call that returns tool calls or a
// finish.
type planner struct {
	state *runState
	tools []lctools.Tool
}

func (p *planner) GetTools() []lctools.Tool { return p.tools }
func (p *planner) GetInputKeys() []string   { return []string{"input"} }
func (p *planner) GetOutputKeys() []string  { return []string{"output"} }

func (p *planner) Plan(
	ctx context.Context,
	_ []schema.AgentStep,
	_ map[string]string,
	_ ...chains.ChainCallOption,
) ([]schema.AgentAction, *schema.AgentFinish, error) {
	agent := p.state.agent
	if err := ctx.Err(); err != nil {
		return nil, nil, err
	}
	p.state.messages = agent.summarizeIfNeeded(ctx, p.state.messages)

	request := make([]llm.ChatMessage, 0, len(p.state.messages)+1)
	request = append(request, llm.ChatMessage{Role: "system", Content: agent.SystemPrompt})
	request = append(request, p.state.messages...)
	tools := make([]llm.Tool, 0, len(agent.Tools))
	for _, binding := range agent.Tools {
		tools = append(tools, binding.Definition)
	}

	answer, usage, err := agent.Model.Stream(ctx, request, tools, p.state.onToken)
	if err != nil {
		return nil, nil, err
	}
	answer.InputTokens = usage.InputTokens
	answer.OutputTokens = usage.OutputTokens
	agent.Tokens.add(usage)
	if usage.InputTokens > 0 {
		agent.Tokens.ContextTokens = usage.InputTokens + usage.OutputTokens
	}

	p.state.messages = append(p.state.messages, answer)
	if p.state.onMessages != nil {
		p.state.onMessages(p.state.messages)
	}
	if len(answer.ToolCalls) == 0 {
		return nil, &schema.AgentFinish{ReturnValues: map[string]any{"output": answer.Content}}, nil
	}

	p.state.maxChars = agent.ContextWindow / 2 / max(len(answer.ToolCalls), 1)
	actions := make([]schema.AgentAction, 0, len(answer.ToolCalls))
	for _, call := range answer.ToolCalls {
		// The executor drops a call it has no tool for, and then the assistant message
		// would have no result to answer it.
		if !agent.hasTool(call.Name) {
			p.state.unknown = append(p.state.unknown, call)
			actions = append(actions, schema.AgentAction{
				Tool: unknownToolName, ToolInput: call.Args, Log: call.Name + " " + call.Args,
			})
			continue
		}
		p.state.ids[call.Name] = append(p.state.ids[call.Name], call.ID)
		actions = append(actions, schema.AgentAction{
			Tool: call.Name, ToolInput: call.Args, ToolID: call.ID,
			Log: call.Name + " " + call.Args,
		})
	}
	return actions, nil, nil
}

func (a *Agent) hasTool(name string) bool {
	for _, binding := range a.Tools {
		if binding.Definition.Function.Name == name {
			return true
		}
	}
	return false
}

// commandTool lets langchaingo's executor call a binding. The executor passes the JSON
// arguments the model wrote, and expects the observation, which the binding already
// formats.
type commandTool struct {
	state   *runState
	binding *ToolBinding
}

func (t *commandTool) Name() string        { return t.binding.Definition.Function.Name }
func (t *commandTool) Description() string { return t.binding.Definition.Function.Description }

func (t *commandTool) Call(ctx context.Context, input string) (string, error) {
	call := llm.ToolCall{
		ID: t.state.nextID(t.Name()), Name: t.Name(), Args: input,
	}
	return t.state.run(ctx, call), nil
}

// unknownTool answers a call to a tool that doesn't exist, so the executor keeps going
// and the model is told to pick another one.
type unknownTool struct {
	state *runState
}

func (t *unknownTool) Name() string        { return unknownToolName }
func (t *unknownTool) Description() string { return "No tool the agent has." }

func (t *unknownTool) Call(ctx context.Context, _ string) (string, error) {
	if len(t.state.unknown) == 0 {
		return "", nil
	}
	call := t.state.unknown[0]
	t.state.unknown = t.state.unknown[1:]
	return t.state.run(ctx, call), nil
}

func (s *runState) run(ctx context.Context, call llm.ToolCall) string {
	if s.onStep != nil {
		s.onStep(describeCall(call, s.agent.secretValues()))
	}
	message := s.agent.runTool(ctx, call, s.maxChars)
	s.messages = append(s.messages, message)
	if s.onMessages != nil {
		s.onMessages(s.messages)
	}
	return message.Content
}

// secretValues is what the sandbox's commands find in their environment. A chat agent
// keeps its context across replies, so they're read each time.
func (a *Agent) secretValues() []string {
	values := []string{}
	if a.Context == nil {
		return values
	}
	for _, secret := range a.Context.Secrets {
		if secret.Value != "" {
			values = append(values, secret.Value)
		}
	}
	return values
}

func describeCall(call llm.ToolCall, secrets []string) string {
	var args map[string]any
	_ = json.Unmarshal([]byte(call.Args), &args)
	var values []string
	for _, value := range args {
		if text, ok := value.(string); ok {
			values = append(values, text)
		}
	}
	description := security.RedactValues(strings.TrimSpace(call.Name+" "+strings.Join(values, " ")), secrets)
	description = security.Redact(description)
	if len(description) > 300 {
		description = description[:300]
	}
	return description
}

func (a *Agent) runTool(ctx context.Context, call llm.ToolCall, maxChars int) llm.ChatMessage {
	toolMessage := func(content string, failed bool) llm.ChatMessage {
		return llm.ChatMessage{
			Role: "tool", Content: content, Name: call.Name,
			ToolCallID: call.ID, Failed: failed,
		}
	}

	// Otherwise, the agent could replace a real secret with the placeholder
	if strings.Contains(call.Args, "[REDACTED_SECRET]") {
		return toolMessage(
			"Not run: [REDACTED_SECRET] stands for a hidden value, so it can't be used in a tool call. Keep the real value by only editing the text around it, or ask the user for help.",
			true,
		)
	}
	var binding *ToolBinding
	for i := range a.Tools {
		if a.Tools[i].Definition.Function.Name == call.Name {
			binding = &a.Tools[i]
			break
		}
	}
	if binding == nil {
		return toolMessage("Error: there's no tool called "+call.Name, true)
	}
	var args map[string]any
	if err := json.Unmarshal([]byte(call.Args), &args); err != nil {
		return toolMessage("Error: the arguments aren't valid JSON: "+err.Error(), true)
	}

	if binding.NeedsConfirmation && a.Confirm != nil {
		ok, err := a.Confirm(ctx, call, args)
		if err != nil {
			return toolMessage("Error: "+err.Error(), true)
		}
		if !ok {
			return toolMessage("The user cancelled this action. Don't try it again unless the user asks.", false)
		}
	}

	output, err := func() (result string, err error) {
		defer func() {
			if recovered := recover(); recovered != nil {
				err = fmt.Errorf("panic: %v", recovered)
			}
		}()
		return binding.Run(ctx, a.Context, args)
	}()

	if err != nil {
		return toolMessage("Error: "+err.Error(), true)
	}
	// Remove secrets before the model, and the logs, see it. The saved ones too, since
	// a command may print one in a format Redact doesn't know
	output = security.RedactValues(output, a.secretValues())
	output = security.Redact(output)
	output = truncateToolOutput(output, maxChars)
	return toolMessage(output, false)
}

// estimateTokens is 2 characters per token, since code and logs tokenize poorly.
func estimateTokens(messages []llm.ChatMessage) int {
	characters := 0
	for _, message := range messages {
		characters += len(message.Content) + len(message.Reasoning)
		for _, call := range message.ToolCalls {
			characters += len(call.Args)
		}
	}
	return characters / 2
}
