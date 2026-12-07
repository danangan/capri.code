"""The backend's entry point. The desktop app runs `api start` and `db migrate`, and
launchd runs `worker start`. Each stops on SIGTERM."""

import multiprocessing
import sys


def main():
    match sys.argv[1:]:
        case ["api", "start"]:
            from loom_code.api import api

            api()
        case ["worker", "start"]:
            from loom_code.worker import worker

            worker()
        case ["db", "migrate"]:
            from loom_code.db import migrate

            migrate()
        case _:
            sys.exit("usage: main api start | worker start | db migrate")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
