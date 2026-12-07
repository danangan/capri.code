"""The API's password. The desktop app creates a new one each time it starts, and gives
it to the API in an environment variable, so it isn't stored anywhere."""

import hmac
import os
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

# Must match ui/src-tauri/src/sidecar/api.rs
TOKEN_ENV = "LOOM_CODE_API_TOKEN"
MIN_CHARS = 32


def take_token() -> str:
    """Removes it from the environment, so the API's subprocesses don't get it."""
    token = os.environ.pop(TOKEN_ENV, "").strip()
    if len(token) < MIN_CHARS:
        raise ValueError(
            f"Set {TOKEN_ENV} to a secret of at least {MIN_CHARS} characters"
        )
    return token


def create_bearer_token_check(token: str) -> Callable[..., None]:
    def check(
        credentials: Annotated[
            HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
        ],
    ):
        sent = credentials.credentials if credentials else ""
        # Takes the same time wherever they differ. Only accepts non-ASCII as bytes.
        if not hmac.compare_digest(sent.encode(), token.encode()):
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                "Missing or wrong API token",
                headers={"WWW-Authenticate": "Bearer"},
            )

    return check
