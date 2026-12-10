package sandbox

// Builds the VM that sandboxes are cloned from, so they don't each have to install
// everything in base.yaml.

import (
	"crypto/sha256"
	_ "embed"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"syscall"
	"time"

	"github.com/danangan/capri/backend-go/pkg/config"
)

//go:embed base.yaml
var template []byte

const deleteTimeout = 120 * time.Second

var ErrLocked = errors.New("the base VM is being built by another process")

// Prefix is namespaced like the data dir, so dev and prod build and keep their own base
// VM.
func Prefix() string {
	return strings.TrimLeft(filepath.Base(config.Load().DataDir), ".") + "-base"
}

func building() string {
	return Prefix() + "-building"
}

const checkCommand = "set -e; test -e /etc/capri-sandbox; gcc --version; git --version; gh --version;" +
	" python --version; pip --version; go version; node --version; npm --version; pnpm --version;" +
	" cargo --version; cargo clippy --version; rustfmt --version"

func baseVMName() string {
	hash := sha256.Sum256(template)
	return fmt.Sprintf("%s-%x", Prefix(), hash[:4])
}

func deleteBaseVM(name string) {
	_, _ = Limactl(deleteTimeout, "delete", "--force", name)
}

// lockBase takes the OS file lock, which it releases if the process dies. It returns
// ErrLocked if it's locked and wait is false.
func lockBase(wait bool) (func(), error) {
	path := filepath.Join(config.Load().DataDir, "sandbox-base.lock")
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return nil, err
	}
	file, err := os.OpenFile(path, os.O_CREATE|os.O_RDWR, 0o600)
	if err != nil {
		return nil, err
	}
	flags := syscall.LOCK_EX
	if !wait {
		flags |= syscall.LOCK_NB
	}
	if err := syscall.Flock(int(file.Fd()), flags); err != nil {
		file.Close()
		return nil, ErrLocked
	}
	return func() {
		_ = syscall.Flock(int(file.Fd()), syscall.LOCK_UN)
		file.Close()
	}, nil
}

func buildBaseVM(name string) error {
	fmt.Printf("Building the sandbox base VM, which takes a few minutes\n")
	deleteBaseVM(building())
	cleanup := func() { deleteBaseVM(building()) }
	if _, err := Limactl(0, "create", "--tty=false", "--name="+building(), writeTemplate()); err != nil {
		cleanup()
		return err
	}
	if _, err := Limactl(0, "start", "--tty=false", "--timeout=30m", building()); err != nil {
		cleanup()
		return err
	}
	// Lima can start a VM whose provisioning failed
	if _, err := Limactl(0, "shell", "--workdir=/", building(), "sudo", "--set-home", "bash", "-lc", checkCommand); err != nil {
		cleanup()
		return err
	}
	// Only a stopped VM can be renamed or cloned
	if _, err := Limactl(0, "stop", building()); err != nil {
		cleanup()
		return err
	}
	if _, err := Limactl(0, "rename", "--tty=false", building(), name); err != nil {
		cleanup()
		return err
	}
	fmt.Printf("Built %s\n", name)
	return nil
}

// writeTemplate writes base.yaml to a private temporary file, so limactl has a path.
func writeTemplate() string {
	hash := sha256.Sum256(template)
	path := filepath.Join(os.TempDir(), fmt.Sprintf("capri-base-%x.yaml", hash[:4]))
	if err := os.WriteFile(path, template, 0o600); err != nil {
		panic(err)
	}
	return path
}

// GetBaseVM returns the name of the base VM for the current template, and builds it
// first if it doesn't exist. Deletes ones for older templates after that.
func GetBaseVM() (string, error) {
	name := baseVMName()
	unlock, err := lockBase(true)
	if err != nil {
		return "", err
	}
	defer unlock()
	output, err := Limactl(0, "list", "--quiet")
	if err != nil {
		return "", err
	}
	names := strings.Fields(output)
	found := false
	for _, candidate := range names {
		if candidate == name {
			found = true
		}
	}
	if !found {
		if err := buildBaseVM(name); err != nil {
			return "", err
		}
		for _, old := range names {
			if strings.HasPrefix(old, Prefix()+"-") && old != building() {
				deleteBaseVM(old)
			}
		}
	}
	return name, nil
}

// DiscardUnfinishedBuild deletes what's left if the process building it was killed. Its
// VM would keep running.
func DiscardUnfinishedBuild() {
	unlock, err := lockBase(false)
	if err != nil {
		return
	}
	defer unlock()
	deleteBaseVM(building())
}
