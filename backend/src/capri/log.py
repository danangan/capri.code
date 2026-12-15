"""Sets up the process's logging, like backend-go's logging package."""

import logging
from pathlib import Path
from typing import TextIO

# color_message is uvicorn's copy of msg with terminal colors
_RESERVED = set(vars(logging.makeLogRecord({}))) | {
    "message",
    "asctime",
    "color_message",
}


def _quote(value: object) -> str:
    text = str(value)
    if not text or any(c in text for c in ' ="\n'):
        return (
            '"'
            + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
            + '"'
        )
    return text


class _Formatter(logging.Formatter):
    """logfmt, as Go's slog writes it, with the folder and file of the source."""

    def __init__(self, component: str):
        super().__init__()
        self._component = component

    def format(self, record: logging.LogRecord) -> str:
        path = Path(record.pathname)
        fields = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": "WARN" if record.levelno == logging.WARNING else record.levelname,
            "source": f"{path.parent.name}/{path.name}:{record.lineno}",
            "msg": record.getMessage(),
            "component": self._component,
        }
        fields |= {k: v for k, v in vars(record).items() if k not in _RESERVED}
        line = " ".join(f"{key}={_quote(value)}" for key, value in fields.items())
        if record.exc_info:
            line += " err=" + _quote(self.formatException(record.exc_info))
        return line


def setup(stream: TextIO, component: str, debug: bool):
    handler = logging.StreamHandler(stream)
    handler.setFormatter(_Formatter(component))
    logging.basicConfig(
        level=logging.DEBUG if debug else logging.INFO, handlers=[handler], force=True
    )
