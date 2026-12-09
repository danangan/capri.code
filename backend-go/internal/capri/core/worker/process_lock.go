package worker

import (
	"os"
	"syscall"
	"time"
)

const pollInterval = 500 * time.Millisecond

// ProcessLock allows one process at a time. It waits for it until isStopping, and
// returns whether it has it. The OS releases it if the process dies.
func ProcessLock(path string, isStopping func() bool) (func(), bool) {
	file, err := os.OpenFile(path, os.O_CREATE|os.O_RDWR, 0o600)
	if err != nil {
		return func() {}, false
	}
	waiting := false
	for {
		err := syscall.Flock(int(file.Fd()), syscall.LOCK_EX|syscall.LOCK_NB)
		if err == nil {
			break
		}
		if isStopping() {
			file.Close()
			return func() {}, false
		}
		if !waiting {
			println("Waiting for another process to release " + path)
			waiting = true
		}
		time.Sleep(pollInterval)
	}
	return func() {
		_ = syscall.Flock(int(file.Fd()), syscall.LOCK_UN)
		file.Close()
	}, true
}
