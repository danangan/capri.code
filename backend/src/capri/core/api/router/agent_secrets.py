import re

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel

from ...agent_secret.dto import AgentSecretUpdate, NewAgentSecret
from ...agent_secret.service import (
    AgentSecretNotFoundError,
    AgentSecretService,
    DuplicateNameError,
)
from .common import ValidationFailed

# An environment variable's name
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")
MAX_VALUE = 20_000
MAX_DESCRIPTION = 500


class AgentSecretCreate(BaseModel):
    name: str = ""
    description: str = ""
    value: str = ""


class AgentSecretChange(BaseModel):
    name: str = ""
    description: str = ""
    value: str | None = None
    """None keeps the saved value."""


def _name_and_description(name: str, description: str) -> tuple[str, str]:
    name = name.strip()
    if not NAME.fullmatch(name):
        raise ValidationFailed(
            "name must be an environment variable's name, such as OPENAI_API_KEY, of"
            " up to 128 characters"
        )
    description = " ".join(description.split())
    if not 1 <= len(description) <= MAX_DESCRIPTION:
        raise ValidationFailed("description must be between 1 and 500 characters")
    return name, description


def _value(value: str) -> str:
    value = value.strip()
    if not value or len(value) > MAX_VALUE or any(c in value for c in "\x00\r\n"):
        raise ValidationFailed("value must be one line of up to 20,000 characters")
    return value


def _not_found():
    return HTTPException(status.HTTP_404_NOT_FOUND, "Secret not found")


def _duplicate():
    return HTTPException(status.HTTP_409_CONFLICT, "Another secret has this name")


def create_agent_secret_router(service: AgentSecretService) -> APIRouter:
    """The values are never returned."""
    router = APIRouter(prefix="/secrets", tags=["secrets"])

    @router.get("")
    def list_secrets():
        return service.list_secrets()

    @router.post("", status_code=status.HTTP_201_CREATED)
    def create_secret(body: AgentSecretCreate):
        name, description = _name_and_description(body.name, body.description)
        value = _value(body.value)
        try:
            return service.create(NewAgentSecret(name, description, value))
        except DuplicateNameError:
            raise _duplicate() from None

    @router.put("/{secret_id}")
    def update_secret(secret_id: str, body: AgentSecretChange):
        name, description = _name_and_description(body.name, body.description)
        value = None if body.value is None else _value(body.value)
        try:
            return service.update(
                secret_id, AgentSecretUpdate(name, description, value)
            )
        except AgentSecretNotFoundError:
            raise _not_found() from None
        except DuplicateNameError:
            raise _duplicate() from None

    @router.delete("/{secret_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_secret(secret_id: str):
        try:
            service.delete(secret_id)
        except AgentSecretNotFoundError:
            raise _not_found() from None
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return router
