package sandbox

import (
	"os"
	"os/exec"
	"path/filepath"

	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/settings"
)

// CreateSandboxProvider is Lima, or this computer when the sandbox setting is off.
func CreateSandboxProvider(store *settings.UserConfigStore) (agent.SandboxProvider, error) {
	if !store.Get().Sandbox.Enabled {
		return NewWorkspaceSandboxProvider(), nil
	}
	return NewLimaSandboxProvider()
}

// DiscardSandbox works whatever the sandbox setting, which may have changed since it was
// created.
func DiscardSandbox(id string) {
	if _, err := exec.LookPath("limactl"); err != nil {
		return
	}
	if provider, err := NewLimaSandboxProvider(); err == nil {
		_ = provider.Discard(id)
	}
}

// StopSandbox stops the VM and keeps what it holds, for a run that will continue. Works
// whatever the sandbox setting, as DiscardSandbox does.
func StopSandbox(id string) {
	if _, err := exec.LookPath("limactl"); err != nil {
		return
	}
	if provider, err := NewLimaSandboxProvider(); err == nil {
		_ = provider.Stop(id)
	}
}

// DeleteSandbox deletes the sandbox's VM and workspace folder, for work that's gone,
// such as a deleted chat. Unlike Stop, which keeps the folder for the next reply or run.
// The VM goes first, so a failure leaves the folder for cleanup-sandboxes.
func DeleteSandbox(id string) {
	DiscardSandbox(id)
	_ = os.RemoveAll(filepath.Join(WorkspaceRoot(), id))
}
