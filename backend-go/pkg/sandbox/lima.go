package sandbox

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"sync"
	"time"

	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/config"
	"github.com/danangan/capri/backend-go/pkg/security"
)

var shellName = regexp.MustCompile(`^[A-Za-z_][A-Za-z0-9_]{0,127}$`)

// A fixed guest path, so the agent never sees the host username
const GuestWorkspaceDir = "/Users/capri/.capri/sandbox"

// Lima's socket path (~/.lima/<name>/ssh.sock.<16 chars>) must stay under 104 chars on
// macOS
const VMIDLength = 12
const discardTimeout = 120 * time.Second

func WorkspaceRoot() string {
	return filepath.Join(config.Load().DataDir, "sandbox")
}

// VMPrefix is namespaced like the data dir, so dev and prod VMs never match each other's
// cleanup or discard.
func VMPrefix() string {
	return trimDot(filepath.Base(config.Load().DataDir)) + "-sandbox"
}

func trimDot(name string) string {
	for len(name) > 0 && name[0] == '.' {
		name = name[1:]
	}
	return name
}

type LimaSandboxProvider struct {
	WorkspaceDir     string
	VMInstancePrefix string

	secretsLock sync.Mutex
	secrets     []agent.SecretEnv
}

// SetSecretEnv is what each command finds in its environment, for the next commands.
// Replacing them is safe: RunCommand holds the lock while it reads them.
func (p *LimaSandboxProvider) SetSecretEnv(secrets []agent.SecretEnv) {
	sorted := make([]agent.SecretEnv, len(secrets))
	copy(sorted, secrets)
	sort.Slice(sorted, func(i, j int) bool { return sorted[i].Name < sorted[j].Name })
	p.secretsLock.Lock()
	defer p.secretsLock.Unlock()
	p.secrets = sorted
}

func NewLimaSandboxProvider() (*LimaSandboxProvider, error) {
	if _, err := exec.LookPath("limactl"); err != nil {
		return nil, fmt.Errorf("Lima is not installed in your system")
	}
	return &LimaSandboxProvider{WorkspaceDir: WorkspaceRoot(), VMInstancePrefix: VMPrefix()}, nil
}

func (p *LimaSandboxProvider) Instructions() string {
	return "Commands run as root in a Debian 13 VM, so they don't need sudo. Python, Go, " +
		"Node.js, Rust (cargo) and common build tools are already installed. The VM " +
		"starts on the first command and that takes a while, so only run commands when " +
		"you need them."
}

func (p *LimaSandboxProvider) name(id string) string {
	short := id
	if len(short) > VMIDLength {
		short = short[:VMIDLength]
	}
	return p.VMInstancePrefix + "-" + short
}

func (p *LimaSandboxProvider) workspace(id string) string {
	return filepath.Join(p.WorkspaceDir, id)
}

func (p *LimaSandboxProvider) guestWorkspace(id string) string {
	return GuestWorkspaceDir + "/" + id
}

func (p *LimaSandboxProvider) Create(id string) error {
	path := p.workspace(id)
	if err := os.MkdirAll(path, 0o700); err != nil {
		return err
	}
	base, err := GetBaseVM()
	if err != nil {
		return err
	}
	name := p.name(id)
	// A VM left stopped for this id, such as one a cleanup worker hasn't deleted yet,
	// keeps its disk and is started again instead of cloned over.
	if status, found := p.vmStatus(id); found {
		if status != "Running" {
			_, err := Limactl(0, "start", "--tty=false", name)
			return err
		}
		return nil
	}
	if _, err := Limactl(0, "clone", "--tty=false",
		"--mount-only="+path+":w",
		"--set=.mounts[0].mountPoint=\""+p.guestWorkspace(id)+"\"",
		base, name,
	); err != nil {
		return err
	}
	if _, err := Limactl(0, "start", "--tty=false", name); err != nil {
		return err
	}
	return nil
}

func (p *LimaSandboxProvider) RunCommand(ctx context.Context, id string, command string, commandSecrets []agent.SecretEnv) agent.CommandResult {
	// The same secrets for the shell and for the redaction, as the next reply or run
	// may set its own. Per-command secrets (e.g. gh/API integration tokens) are merged
	// only for this invocation and are never placed in host process argv.
	p.secretsLock.Lock()
	secrets := append([]agent.SecretEnv(nil), p.secrets...)
	p.secretsLock.Unlock()
	secrets = append(secrets, commandSecrets...)
	if leaked := leakedSecretInCommand(command, secrets); leaked != "" {
		return agent.CommandResult{ReturnCode: 1, Stderr: "refused: command contains a secret value (" + leaked + "); pass secrets via sandbox environment instead"}
	}
	execCommand := exec.CommandContext(ctx, "limactl", "shell",
		"--workdir="+p.guestWorkspace(id), p.name(id),
		"sudo", "--set-home", "bash", "-lc", withSecrets(secrets, command))
	var stdout, stderr strings.Builder
	execCommand.Stdout = &stdout
	execCommand.Stderr = &stderr
	execCommand.Stdin = strings.NewReader(prelude(secrets))
	err := execCommand.Run()
	code := 0
	if err != nil {
		if exitError, ok := err.(*exec.ExitError); ok {
			code = exitError.ExitCode()
		} else {
			code = 1
			stderr.WriteString(err.Error())
		}
	}
	// Before the values go anywhere they aren't meant to, such as a file that outlives
	// the run
	return agent.CommandResult{
		ReturnCode: code,
		Stdout:     security.RedactValues(stdout.String(), secretValues(secrets)),
		Stderr:     security.RedactValues(stderr.String(), secretValues(secrets)),
	}
}

// withSecrets reads the secrets from stdin, which only this command's shell sees, and
// not from the command line, which ps would show. They're unset first, so a command
// that leaves something running in the background, such as a server, doesn't keep them.
func withSecrets(secrets []agent.SecretEnv, command string) string {
	if len(secrets) == 0 {
		return command
	}
	names := make([]string, 0, len(secrets))
	for _, secret := range secrets {
		names = append(names, secret.Name)
	}
	// Not &&, so a line that fails, such as a name the shell refuses, doesn't stop the
	// command from running
	return `eval "$(cat)"; unset ` + strings.Join(names, " ") + `; ` + command
}

// prelude is the shell that sets the secrets, without any output, so it can't land in
// the command's own. A name a shell can't set is skipped as defense in depth: the only
// caller filters with agent_secret.ShellName, but the prelude must not emit a broken
// export line even if an unchecked name reaches it.
func prelude(secrets []agent.SecretEnv) string {
	var script strings.Builder
	for _, secret := range secrets {
		if !shellName.MatchString(secret.Name) {
			continue
		}
		script.WriteString("export " + secret.Name + "=" + quoteForShell(secret.Value) + "\n")
	}
	return script.String()
}

func secretValues(secrets []agent.SecretEnv) []string {
	values := make([]string, 0, len(secrets))
	for _, secret := range secrets {
		if secret.Value != "" {
			values = append(values, secret.Value)
		}
	}
	return values
}

func quoteForShell(value string) string {
	return "'" + strings.ReplaceAll(value, "'", `'\''`) + "'"
}

// Stop stops the VM and keeps its disk, so a finished task's data is still there to retry
// with. The cleanup worker deletes it once it has gone unused for long enough.
func (p *LimaSandboxProvider) Stop(id string) error {
	status, found := p.vmStatus(id)
	// A VM that never started, or is already stopped, has nothing to stop
	if !found || status == "Stopped" {
		return nil
	}
	_, err := Limactl(discardTimeout, "stop", p.name(id))
	return err
}

// vmStatus is the VM's status, and whether it exists at all.
func (p *LimaSandboxProvider) vmStatus(id string) (string, bool) {
	output, err := Limactl(0, "list", "--json")
	if err != nil {
		return "", false
	}
	name := p.name(id)
	for _, line := range strings.Split(output, "\n") {
		if strings.TrimSpace(line) == "" {
			continue
		}
		var vm struct {
			Name   string `json:"name"`
			Status string `json:"status"`
		}
		if json.Unmarshal([]byte(line), &vm) != nil {
			continue
		}
		if vm.Name == name {
			return vm.Status, true
		}
	}
	return "", false
}

// Discard deletes the VM in any state, such as partly started, or does nothing if there
// isn't one. Also cleans up if it was killed while building the base VM.
func (p *LimaSandboxProvider) Discard(id string) error {
	defer DiscardUnfinishedBuild()
	_, err := Limactl(discardTimeout, "delete", "--force", p.name(id))
	return err
}
