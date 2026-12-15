import logging
import signal
import time
from collections.abc import Callable
from threading import Thread

from ..config import Config
from ..sandbox.cleanup import delete_stale_sandboxes
from .process_lock import process_lock

logger = logging.getLogger(__name__)

# The cleanup worker deletes the VMs and workspace folders of finished work once they
# have gone unused for this long, which is what makes a finished task's VM worth keeping.
RETENTION_HOURS = 24
SCAN_INTERVAL_SECONDS = 60 * 60
STOP_CHECK_SECONDS = 1


class CleanupWorker:
    """Deletes the sandboxes no one has used for RETENTION_HOURS, so a stopped task's VM
    isn't kept forever. One at a time. The app starts and stops it with the worker."""

    def __init__(
        self,
        config: Config,
        delete_stale: Callable[[float], list[str]] = delete_stale_sandboxes,
        interval: float = SCAN_INTERVAL_SECONDS,
    ):
        self._config = config
        self._delete_stale = delete_stale
        self._interval = interval
        # A plain flag, since setting a threading.Event in a signal handler can deadlock
        self._stopping = False

    def start(self):
        """Returns once stopped. A scan in progress finishes first, so it never leaves a
        sandbox half deleted."""
        self._stopping = False
        signal.signal(signal.SIGINT, self._on_signal)
        signal.signal(signal.SIGTERM, self._on_signal)
        lock = self._config.database_path.with_suffix(".cleanup.lock")
        with process_lock(lock, lambda: self._stopping) as acquired:
            if not acquired or self._stopping:
                return
            scans = Thread(target=self._run_cleanups)
            scans.start()
            logger.info("Cleanup worker ready")
            try:
                # The main thread only waits, since only it gets signals
                while not self._stopping and scans.is_alive():
                    time.sleep(STOP_CHECK_SECONDS)
            finally:
                self._stopping = True
                scans.join()

    def stop(self):
        """Ends it after the scan in progress."""
        self._stopping = True

    def _on_signal(self, signum, _):
        logger.info(
            "Stopping the cleanup worker after the scan in progress (%s)",
            signal.Signals(signum).name,
        )
        self.stop()

    def _run_cleanups(self):
        while not self._stopping:
            self._cleanup()
            until = time.monotonic() + self._interval
            while not self._stopping and time.monotonic() < until:
                time.sleep(min(STOP_CHECK_SECONDS, self._interval))

    def _cleanup(self):
        try:
            for id in self._delete_stale(RETENTION_HOURS):
                logger.info("Deleted an unused sandbox %s", id)
        except Exception:
            # A scan that fails shouldn't stop it: the next one may succeed
            logger.warning("Could not clean up the sandboxes", exc_info=True)


def run():
    config = Config()
    logging.basicConfig(level=logging.DEBUG if config.debug else logging.INFO)
    CleanupWorker(config).start()
