"""What the routers share, in backend-go's shapes."""

from fastapi import Request, status
from fastapi.responses import JSONResponse

STRICT_BOOLS = {
    # As Go's strconv.ParseBool reads them
    **dict.fromkeys(("1", "t", "T", "TRUE", "true", "True"), True),
    **dict.fromkeys(("0", "f", "F", "FALSE", "false", "False"), False),
}


class ValidationFailed(Exception):
    """Answered with FastAPI's validation error shape, which the UI joins."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def validation(message: str) -> JSONResponse:
    return JSONResponse(
        {"detail": [{"msg": message}]},
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
    )


def pagination(request: Request) -> tuple[int, int]:
    """limit (1 to 100, 10 by default) and offset from the query."""
    query = request.query_params
    limit, offset = 10, 0
    if raw := query.get("limit"):
        limit = _int(raw)
        if limit is None or not 1 <= limit <= 100:
            raise ValidationFailed("limit must be between 1 and 100")
    if raw := query.get("offset"):
        offset = _int(raw)
        if offset is None or offset < 0:
            raise ValidationFailed("offset must be at least 0")
    return limit, offset


def query_bool(request: Request, name: str) -> bool | None:
    raw = request.query_params.get(name)
    if not raw:
        return None
    if raw not in STRICT_BOOLS:
        raise ValidationFailed(f"{name} must be a boolean")
    return STRICT_BOOLS[raw]


def _int(raw: str) -> int | None:
    try:
        return int(raw)
    except ValueError:
        return None
