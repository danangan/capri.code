package main

import (
	"fmt"
	"os"
	"strconv"
	"strings"

	"github.com/danangan/capri/backend-go/pkg/api"
	"github.com/danangan/capri/backend-go/pkg/config"
	"github.com/danangan/capri/backend-go/pkg/llm_gateway"
	"github.com/danangan/capri/backend-go/pkg/logging"
	"github.com/danangan/capri/backend-go/pkg/sandbox"
	"github.com/danangan/capri/backend-go/pkg/worker"
)

func run() int {
	args := os.Args[1:]
	command := strings.Join(args, " ")
	component := "cli"
	if len(args) > 0 {
		component = args[0]
	}
	logging.Setup(os.Stderr, component, config.Load().Debug)
	switch command {
	case "api start":
		return api.Run()
	case "llm-gateway start":
		return llm_gateway.Run()
	case "worker start":
		return worker.Run()
	case "cleanup-worker start":
		return worker.RunCleanupWorker()
	case "db migrate":
		return Migrate()
	}
	if len(args) > 0 && args[0] == "cleanup-sandboxes" {
		return cleanupSandboxes(args[1:])
	}
	fmt.Fprintln(os.Stderr, "usage: capri api start | llm-gateway start | worker start | cleanup-worker start | db migrate | cleanup-sandboxes [--hours N] [--delete]")
	return 2
}

func cleanupSandboxes(args []string) int {
	hours := 24.0
	doDelete := false
	for i := 0; i < len(args); i++ {
		switch args[i] {
		case "--delete":
			doDelete = true
		case "--hours":
			if i+1 >= len(args) {
				fmt.Fprintln(os.Stderr, "cleanup-sandboxes: --hours needs a value")
				return 2
			}
			value, err := strconv.ParseFloat(args[i+1], 64)
			if err != nil {
				fmt.Fprintln(os.Stderr, "cleanup-sandboxes: --hours needs a number")
				return 2
			}
			hours = value
			i++
		default:
			fmt.Fprintf(os.Stderr, "cleanup-sandboxes: unknown argument %s\n", args[i])
			return 2
		}
	}
	return sandbox.CleanupSandboxes(hours, doDelete)
}
