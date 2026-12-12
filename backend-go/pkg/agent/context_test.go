package agent

import (
	"context"
	"testing"
)

// closeRecordingProvider records what Close does to the sandbox.
type closeRecordingProvider struct {
	stopped   bool
	discarded bool
}

func (*closeRecordingProvider) Instructions() string { return "" }
func (*closeRecordingProvider) Create(string) error  { return nil }
func (p *closeRecordingProvider) Stop(string) error {
	p.stopped = true
	return nil
}
func (p *closeRecordingProvider) Discard(string) error {
	p.discarded = true
	return nil
}
func (*closeRecordingProvider) RunCommand(context.Context, string, string, []SecretEnv) CommandResult {
	return CommandResult{}
}

// A task's VM is stopped and kept, so the run can be retried with its files still there.
// The cleanup worker deletes it once it goes unused.
func TestATasksSandboxIsStoppedAndKept(t *testing.T) {
	provider := &closeRecordingProvider{}
	agentContext := AgentContextScope("run-id", "", nil, provider, nil)
	agentContext.RetainSandbox = true
	agentContext.SandboxCreated = true
	agentContext.Close()
	if !provider.stopped {
		t.Fatal("the VM wasn't stopped")
	}
	if provider.discarded {
		t.Fatal("the VM was deleted, so a retry would start over")
	}
}

// A chat reuses its id for the next reply, so its VM goes rather than outliving the agent.
func TestAChatsSandboxIsDeleted(t *testing.T) {
	provider := &closeRecordingProvider{}
	agentContext := AgentContextScope("chat-id", "", nil, provider, nil)
	agentContext.SandboxCreated = true
	agentContext.Close()
	if !provider.discarded {
		t.Fatal("the VM was kept for a reply that starts a new one")
	}
}

// Work that never started a sandbox has nothing to stop, either way.
func TestCloseWithoutASandboxDoesNothing(t *testing.T) {
	provider := &closeRecordingProvider{}
	agentContext := AgentContextScope("run-id", "", nil, provider, nil)
	agentContext.Close()
	if provider.stopped || provider.discarded {
		t.Fatal("it touched a sandbox that was never created")
	}
}
