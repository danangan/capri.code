"""The backend's entry point, as backend-go's cmd/capri. The desktop app runs `api
start` and `db migrate`, and launchd runs the gateway and the workers. Each stops on
SIGTERM."""

import multiprocessing
import sys

USAGE = (
    "usage: capri api start | llm-gateway start | worker start | cleanup-worker start"
    " | db migrate | cleanup-sandboxes [--hours N] [--delete]"
)


def run(args: list[str]) -> int:
    """Returns the process's exit code."""
    from capri import log
    from capri.core.config import Config

    log.setup(sys.stderr, args[0] if args else "cli", Config().debug)
    match args:
        case ["api", "start"]:
            from capri.core.api import run as run_api

            run_api()
        case ["llm-gateway", "start"]:
            from capri.core.llm_gateway.run import run as run_gateway

            return run_gateway()
        case ["worker", "start"]:
            from capri.core.worker.worker import run as run_worker

            run_worker()
        case ["cleanup-worker", "start"]:
            from capri.core.worker.cleanup import run as run_cleanup_worker

            run_cleanup_worker()
        case ["db", "migrate"]:
            from capri.db import migrate

            migrate()
        case ["cleanup-sandboxes", *options]:
            return cleanup_sandboxes(options)
        case _:
            print(USAGE, file=sys.stderr)
            return 2
    return 0


def cleanup_sandboxes(options: list[str]) -> int:
    from capri.core.sandbox.cleanup import cleanup_sandboxes as cleanup

    hours, delete = 24.0, False
    i = 0
    while i < len(options):
        match options[i]:
            case "--delete":
                delete = True
            case "--hours":
                if i + 1 >= len(options):
                    print("cleanup-sandboxes: --hours needs a value", file=sys.stderr)
                    return 2
                try:
                    hours = float(options[i + 1])
                except ValueError:
                    print("cleanup-sandboxes: --hours needs a number", file=sys.stderr)
                    return 2
                i += 1
            case other:
                print(f"cleanup-sandboxes: unknown argument {other}", file=sys.stderr)
                return 2
        i += 1
    return cleanup(hours, delete)


def main():
    sys.exit(run(sys.argv[1:]))


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
