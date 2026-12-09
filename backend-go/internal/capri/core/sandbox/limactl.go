package sandbox

import (
	"errors"
	"os/exec"
	"strings"
	"time"
)

// Limactl runs limactl and returns its output.
func Limactl(timeout time.Duration, args ...string) (string, error) {
	command := exec.Command("limactl", args...)
	var stdout, stderr strings.Builder
	command.Stdout = &stdout
	command.Stderr = &stderr
	if timeout > 0 {
		timer := time.AfterFunc(timeout, func() {
			if command.Process != nil {
				_ = command.Process.Kill()
			}
		})
		defer timer.Stop()
	}
	err := command.Run()
	if err != nil {
		message := stderr.String()
		if message == "" {
			message = err.Error()
		}
		return stdout.String(), errors.New("limactl " + strings.Join(args, " ") + " failed: " + strings.TrimSpace(message))
	}
	return stdout.String(), nil
}
