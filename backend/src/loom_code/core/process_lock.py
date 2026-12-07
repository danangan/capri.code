import fcntl
import logging
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path

logger = logging.getLogger(__name__)

POLL_SECONDS = 0.5


@contextmanager
def process_lock(
    path: Path, is_stopping: Callable[[], bool] = lambda: False
) -> Generator[bool]:
    """Allows one process at a time. Waits for it until is_stopping, and yields whether
    it has it. The OS releases it if the process dies."""
    with path.open("w") as file:
        waiting = False
        while True:
            try:
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if is_stopping():
                    yield False
                    return
                if not waiting:
                    logger.info("Waiting for another process to release %s", path.name)
                    waiting = True
                time.sleep(POLL_SECONDS)
        yield True
