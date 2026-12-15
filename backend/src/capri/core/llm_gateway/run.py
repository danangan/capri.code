import logging
import secrets
import socket
import sys
from urllib.parse import urlsplit

import uvicorn

from ... import log
from ..config import Config
from ..db.schema import needs_upgrade
from ..llm.errors import LLMUnavailableError
from ..llm.gateway import Endpoint, load_endpoint, save_endpoint
from ..settings.store import open_user_config_store
from .app import create_app

logger = logging.getLogger(__name__)

HOST = "127.0.0.1"
SHUTDOWN_TIMEOUT_SECONDS = 8
"""Longer than a reply usually takes to finish streaming, shorter than the app's wait."""


def run() -> int:
    """Serves the gateway until SIGTERM or SIGINT. Keeps the port and token it had
    before, if it can, so the worker's runs in progress reach it again after a
    restart."""
    config = Config()
    log.setup(sys.stderr, "llm-gateway", config.debug)
    database = config.database_path
    try:
        if needs_upgrade(database):
            logger.error(
                "The database is from an older version. Run `capri db migrate` first."
            )
            return 1
        store = open_user_config_store(database)
    except Exception:
        logger.exception("Could not open the settings")
        return 1

    try:
        previous = load_endpoint(database)
    except LLMUnavailableError:
        previous = None
    token = previous.token if previous else secrets.token_hex(32)
    listener = listen(previous.url if previous else "")
    host, port = listener.getsockname()[:2]
    endpoint = Endpoint(url=f"http://{host}:{port}/v1", token=token)
    save_endpoint(database, endpoint)

    server = uvicorn.Server(
        uvicorn.Config(
            create_app(token, store.get_providers),
            log_config=None,
            log_level="warning",
            access_log=False,
            timeout_graceful_shutdown=SHUTDOWN_TIMEOUT_SECONDS,
        )
    )
    logger.info("LLM gateway ready", extra={"url": endpoint.url})
    server.run(sockets=[listener])
    return 0


def listen(previous_url: str) -> socket.socket:
    """Takes the previous port if it's free, otherwise any."""
    try:
        port = urlsplit(previous_url).port
    except ValueError:
        port = None
    if port:
        try:
            return _bind(port)
        except OSError:
            pass
    return _bind(0)


def _bind(port: int) -> socket.socket:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        listener.bind((HOST, port))
        listener.listen()
    except OSError:
        listener.close()
        raise
    return listener
