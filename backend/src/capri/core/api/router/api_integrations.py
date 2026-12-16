from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, status
from pydantic import AfterValidator, BaseModel, Field, SecretStr, StringConstraints

from ...api_integration.dto import AuthMethod, NewApiIntegration
from ...api_integration.service import (
    ApiIntegrationNotFoundError,
    ApiIntegrationService,
    DuplicateNameError,
)


def _check_base_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("must be an http or https URL")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError("must not have credentials, a query or a fragment")
    return url.rstrip("/")


def _check_secret(secret: SecretStr) -> SecretStr:
    value = secret.get_secret_value().strip()
    if not value or len(value) > 20_000 or any(c in value for c in "\r\n"):
        raise ValueError("must be one line of up to 20,000 characters")
    return SecretStr(value)


BaseUrl = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=2000),
    AfterValidator(_check_base_url),
]


class ApiIntegrationCreate(BaseModel):
    name: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
        Field(description="How the agent chooses it", examples=["GitLab"]),
    ]
    description: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=2000),
        Field(description="What the API is for, which the agent reads"),
    ]
    auth_method: AuthMethod = "bearer_token"
    base_url: BaseUrl = Field(
        description="The secret is only sent to URLs under it",
        examples=["https://gitlab.com/api/v4"],
    )
    secret: Annotated[
        SecretStr,
        AfterValidator(_check_secret),
        Field(description="Sent as a bearer token, and never returned"),
    ]

    def to_dto(self) -> NewApiIntegration:
        return NewApiIntegration(
            name=self.name,
            description=self.description,
            auth_method=self.auth_method,
            base_url=self.base_url,
            secret=self.secret.get_secret_value(),
        )


class ApiIntegrationPublic(BaseModel):
    """Its secret is never returned."""

    id: str
    name: str
    description: str
    auth_method: AuthMethod
    base_url: str
    created_at: str
    updated_at: str


def create_api_integration_router(service: ApiIntegrationService) -> APIRouter:
    router = APIRouter(prefix="/api-integrations")

    @router.get("", response_model=list[ApiIntegrationPublic])
    def list_api_integrations():
        return service.list_integrations()

    @router.post(
        "", status_code=status.HTTP_201_CREATED, response_model=ApiIntegrationPublic
    )
    def create_api_integration(request: ApiIntegrationCreate):
        try:
            return service.create(request.to_dto())
        except DuplicateNameError:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Another API integration has this name"
            ) from None

    @router.delete("/{integration_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_api_integration(integration_id: str):
        try:
            service.delete(integration_id)
        except ApiIntegrationNotFoundError:
            raise HTTPException(status.HTTP_404_NOT_FOUND) from None

    return router
