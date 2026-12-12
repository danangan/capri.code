package sandbox

import (
	"log/slog"
	"os"
	"os/exec"
	"path/filepath"

	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/settings"
)

var (
	lookPath           = exec.LookPath
	newSandboxDisposer = func() (sandboxDisposer, error) {
		return NewLimaSandboxProvider()
	}
	removeAll = os.RemoveAll
)

type sandboxDisposer interface {
	Discard(string) error
	Stop(string) error
}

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
	if _, err := lookPath("limactl"); err != nil {
		return
	}
	provider, err := newSandboxDisposer()
	if err != nil {
		slog.Error("Failed to create the sandbox provider for discard", "sandbox", id, "err", err)
		return
	}
	if err := provider.Discard(id); err != nil {
		slog.Error("Failed to discard the sandbox", "sandbox", id, "err", err)
	}
}

// StopSandbox stops the VM and keeps what it holds, for a run that will continue. Works
// whatever the sandbox setting, as DiscardSandbox does.
func StopSandbox(id string) {
	if _, err := lookPath("limactl"); err != nil {
		return
	}
	provider, err := newSandboxDisposer()
	if err != nil {
		slog.Error("Failed to create the sandbox provider for stop", "sandbox", id, "err", err)
		return
	}
	if err := provider.Stop(id); err != nil {
		slog.Error("Failed to stop the sandbox", "sandbox", id, "err", err)
	}
}

// DeleteSandbox deletes the sandbox's VM and workspace folder, for work that's gone,
// such as a deleted chat. Unlike Stop, which keeps the folder for the next reply or run.
// The VM goes first, so a failure leaves the folder for cleanup-sandboxes.
func DeleteSandbox(id string) {
	DiscardSandbox(id)
	path := filepath.Join(WorkspaceRoot(), id)
	if err := removeAll(path); err != nil {
		slog.Error("Failed to delete the sandbox workspace", "sandbox", id, "path", path, "err", err)
	}
}
