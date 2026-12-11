package sandbox

// Deletes stale sandbox VMs and workspaces. Previews unless delete is true.

import (
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"syscall"
	"time"

	"github.com/danangan/capri/backend-go/pkg/config"
	"github.com/danangan/capri/backend-go/pkg/db"
)

// Run and chat ids are UUIDs: the app's have dashes, the evals' don't.
var workspacePattern = regexp.MustCompile(`^(?:[0-9a-f]{32}|[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12})$`)

type Sandbox struct {
	VMName     string
	VMDir      string
	VMStatus   string
	Workspaces []string
}

func (s *Sandbox) Paths() []string {
	paths := []string{}
	if s.VMDir != "" {
		paths = append(paths, s.VMDir)
	}
	return append(paths, s.Workspaces...)
}

func (s *Sandbox) LastUsed() time.Time {
	latest := time.Time{}
	for _, path := range s.Paths() {
		info, err := os.Stat(path)
		if err == nil && info.ModTime().After(latest) {
			latest = info.ModTime()
		}
	}
	return latest
}

func (s *Sandbox) IsStale(cutoff time.Time) bool {
	return (s.VMStatus == "" || s.VMStatus == "Stopped") && s.LastUsed().Before(cutoff)
}

func (s *Sandbox) Delete() error {
	// Without --force, limactl refuses to delete a VM that has since started. The VM
	// goes first so that a failure leaves its workspace in place.
	if s.VMName != "" {
		command := exec.Command("limactl", "delete", "--tty=false", s.VMName)
		if err := command.Run(); err != nil {
			return err
		}
	}
	for _, workspace := range s.Workspaces {
		if err := os.RemoveAll(workspace); err != nil {
			return err
		}
	}
	return nil
}

// FindSandboxes groups each VM with its workspace by the id prefix they share.
func FindSandboxes(workspaceRoot string) (map[string]*Sandbox, error) {
	sandboxes := findWorkspaces(workspaceRoot)

	command := exec.Command("limactl", "list", "--json")
	output, err := command.Output()
	if err != nil {
		return nil, err
	}
	pattern := regexp.MustCompile("^" + regexp.QuoteMeta(VMPrefix()) + "-([0-9a-f-]{" + fmt.Sprint(VMIDLength) + "})$")
	for _, line := range strings.Split(string(output), "\n") {
		if strings.TrimSpace(line) == "" {
			continue
		}
		var vm struct {
			Name   string `json:"name"`
			Dir    string `json:"dir"`
			Status string `json:"status"`
		}
		if json.Unmarshal([]byte(line), &vm) != nil {
			continue
		}
		match := pattern.FindStringSubmatch(vm.Name)
		if match == nil {
			continue
		}
		sandbox := sandboxes[match[1]]
		if sandbox == nil {
			sandbox = &Sandbox{}
			sandboxes[match[1]] = sandbox
		}
		sandbox.VMName = vm.Name
		sandbox.VMDir = vm.Dir
		sandbox.VMStatus = vm.Status
	}
	return sandboxes, nil
}

// findWorkspaces groups the workspace folders by the id prefix they share.
func findWorkspaces(workspaceRoot string) map[string]*Sandbox {
	sandboxes := map[string]*Sandbox{}
	entries, err := os.ReadDir(workspaceRoot)
	if err == nil {
		for _, entry := range entries {
			info, err := entry.Info()
			if err != nil || !entry.IsDir() || info.Mode()&os.ModeSymlink != 0 {
				continue
			}
			if !workspacePattern.MatchString(entry.Name()) {
				continue
			}
			key := entry.Name()
			if len(key) > VMIDLength {
				key = key[:VMIDLength]
			}
			sandbox := sandboxes[key]
			if sandbox == nil {
				sandbox = &Sandbox{}
				sandboxes[key] = sandbox
			}
			sandbox.Workspaces = append(sandbox.Workspaces, filepath.Join(workspaceRoot, entry.Name()))
		}
	}
	return sandboxes
}

// FindKeysInUse returns chats' and unfinished runs' keys. Chats use their folder again,
// and unfinished runs don't always have a VM.
func FindKeysInUse(databasePath string) (map[string]bool, error) {
	engine, err := db.Connect(databasePath, true, "")
	if err != nil {
		return nil, err
	}
	defer engine.Close()
	rows, err := engine.DB.Query(`
		SELECT id FROM chats
		UNION
		SELECT id FROM runs WHERE status IN ('running', 'cancelling', 'interrupted')`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	keys := map[string]bool{}
	for rows.Next() {
		var id string
		if err := rows.Scan(&id); err != nil {
			return nil, err
		}
		if len(id) > VMIDLength {
			id = id[:VMIDLength]
		}
		keys[id] = true
	}
	return keys, rows.Err()
}

func diskUsage(path string) int64 {
	var total int64
	_ = filepath.Walk(path, func(_ string, info os.FileInfo, err error) error {
		if err != nil {
			return nil
		}
		if stat, ok := info.Sys().(*syscall.Stat_t); ok {
			// VM disks are sparse, so count allocated blocks instead of file sizes
			total += stat.Blocks * 512
		}
		return nil
	})
	return total
}

// staleSandboxes returns the sandboxes that are stopped or missing and unused for the
// given hours, skipping saved chats and unfinished runs.
func staleSandboxes(hours float64) (map[string]*Sandbox, []string, error) {
	sandboxes, err := FindSandboxes(WorkspaceRoot())
	if err != nil {
		return nil, nil, fmt.Errorf("could not list the sandboxes: %w", err)
	}
	databasePath := config.Load().DatabasePath
	inUse, err := FindKeysInUse(databasePath)
	if err != nil {
		return nil, nil, fmt.Errorf("%s can't be read: %w", databasePath, err)
	}
	cutoff := time.Now().Add(-time.Duration(hours * float64(time.Hour)))
	return sandboxes, staleKeys(sandboxes, inUse, cutoff), nil
}

// staleKeys is the sandboxes to delete: the ones nothing is using and that are stopped or
// missing, and were last used before the cutoff. A running VM is never one.
func staleKeys(sandboxes map[string]*Sandbox, inUse map[string]bool, cutoff time.Time) []string {
	stale := []string{}
	for key, sandbox := range sandboxes {
		if !inUse[key] && sandbox.IsStale(cutoff) {
			stale = append(stale, key)
		}
	}
	sortStrings(stale)
	return stale
}

// DeleteStaleSandboxes deletes the sandboxes stopped and unused for the given hours, and
// returns the keys it deleted. It's what the cleanup worker runs, so a finished task's VM
// and folder stay until they're this old. Nothing is deleted if the database can't be
// read, since that's what says which sandboxes are in use.
func DeleteStaleSandboxes(hours float64) ([]string, error) {
	if _, err := exec.LookPath("limactl"); err != nil {
		return nil, fmt.Errorf("limactl is required")
	}
	sandboxes, stale, err := staleSandboxes(hours)
	if err != nil {
		return nil, err
	}
	deleted := make([]string, 0, len(stale))
	for _, key := range stale {
		if err := sandboxes[key].Delete(); err != nil {
			return deleted, fmt.Errorf("%s: %w", key, err)
		}
		deleted = append(deleted, key)
	}
	return deleted, nil
}

// CleanupSandboxes deletes sandboxes unused for the given hours, or previews them. It
// returns the process exit code.
func CleanupSandboxes(hours float64, doDelete bool) int {
	// Rejects nan too. A new VM is briefly "Stopped" before its first start.
	if !(hours >= 1) {
		fmt.Fprintln(os.Stderr, "cleanup-sandboxes: --hours must be at least 1")
		return 2
	}
	if _, err := exec.LookPath("limactl"); err != nil {
		fmt.Fprintln(os.Stderr, "limactl is required")
		return 1
	}
	sandboxes, staleKeys, err := staleSandboxes(hours)
	if err != nil {
		fmt.Fprintf(os.Stderr, "Nothing was deleted, because %v\n", err)
		return 1
	}

	var total int64
	failed := false
	for _, key := range staleKeys {
		sandbox := sandboxes[key]
		var size int64
		for _, path := range sandbox.Paths() {
			size += diskUsage(path)
		}
		age := time.Since(sandbox.LastUsed()).Hours()
		parts := []string{}
		if sandbox.VMName != "" {
			parts = append(parts, "VM")
		}
		if len(sandbox.Workspaces) > 0 {
			parts = append(parts, "workspace")
		}
		fmt.Printf("%s  %s  %.2f GB  unused for %.0fh\n", key, strings.Join(parts, " + "), float64(size)/1e9, age)
		if doDelete {
			if err := sandbox.Delete(); err != nil {
				fmt.Fprintf(os.Stderr, "%s  failed: %v\n", key, err)
				failed = true
				continue
			}
		}
		total += size
	}

	kept := fmt.Sprintf("%d in use or recent kept", len(sandboxes)-len(staleKeys))
	if doDelete {
		fmt.Printf("Deleted up to %.1f GB, %s\n", float64(total)/1e9, kept)
	} else {
		fmt.Printf("Would delete %d, up to %.1f GB, %s\n", len(staleKeys), float64(total)/1e9, kept)
		if len(staleKeys) > 0 {
			fmt.Println("Run again with --delete to delete them")
		}
	}
	if failed {
		return 1
	}
	return 0
}

func sortStrings(values []string) {
	for i := 0; i < len(values); i++ {
		for j := i + 1; j < len(values); j++ {
			if values[j] < values[i] {
				values[i], values[j] = values[j], values[i]
			}
		}
	}
}
