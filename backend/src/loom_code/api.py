import logging
import sys

import uvicorn

from .core.api.app import create_app
from .core.api.token import take_token
from .core.config import Config
from .core.database.upgrade import needs_upgrade

SHUTDOWN_TIMEOUT_SECONDS = 5


def api():
    api_token = take_token()
    config = Config()
    logging.basicConfig(level=logging.DEBUG if config.debug else logging.INFO)
    if needs_upgrade(config.database_path):
        sys.exit("The database is from an older version. Run `main db migrate` first.")

    app = create_app(config, api_token)

    # Stops on SIGTERM, waiting this long for open requests, such as streams
    uvicorn.run(
        app,
        host=config.host,
        port=config.port,
        timeout_graceful_shutdown=SHUTDOWN_TIMEOUT_SECONDS,
    )
