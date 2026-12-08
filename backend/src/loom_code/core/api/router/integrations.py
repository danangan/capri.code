from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from ...integrations import dto
from ...integrations.base import IntegrationCategory, IntegrationStatus
from ...integrations.dto import MAX_NAME_LENGTH
from ...integrations.service import InstanceError, IntegrationService


class InstanceSettings(BaseModel):
    name: Annotated[
        str,
        Field(
            description="Part of its tools' names",
            pattern=r"^[A-Za-z0-9][A-Za-z0-9 _-]*$",
            max_length=MAX_NAME_LENGTH,
            examples=["Web shop"],
        ),
    ]
    status: IntegrationStatus = IntegrationStatus.ENABLED
    secrets: Annotated[
        dict[str, str],
        Field(
            description="The name of the secret each secret field uses",
            examples=[{"api_token": "WORK_JIRA_TOKEN"}],
        ),
    ] = {}
    static: Annotated[
        dict[str, str],
        Field(
            description="Non-sensitive values stored directly on the instance",
            examples=[{"site_url": "https://example.atlassian.net"}],
        ),
    ] = {}

    def to_dto(self) -> dto.InstanceSettings:
        return dto.InstanceSettings(
            name=self.name, status=self.status, secrets=self.secrets, static=self.static
        )


class InstancePublic(InstanceSettings):
    id: str
    tool_prefix: str = Field(description="What its tools' names start with")
    problems: list[str] = Field(description="Why it can't be used, if it can't")


class InstanceCreated(BaseModel):
    id: str


class IntegrationFieldPublic(BaseModel):
    key: str
    label: str
    description: str
    secret: bool
    required: bool
    default: str | None


class IntegrationToolPublic(BaseModel):
    name: str
    description: str
    makes_changes: bool


class IntegrationPublic(BaseModel):
    id: str
    name: str
    category: IntegrationCategory
    summary: str
    description: str = Field(description="Markdown")
    fields: list[IntegrationFieldPublic]
    tools: list[IntegrationToolPublic]
    instances: list[InstancePublic]


def create_integration_router(
    integration_service: IntegrationService,
) -> APIRouter:
    router = APIRouter()

    @router.get("/integrations", response_model=list[IntegrationPublic])
    def list_integrations():
        return integration_service.list_integrations()

    @router.post(
        "/integrations/{integration_id}/instances",
        status_code=status.HTTP_201_CREATED,
        response_model=InstanceCreated,
    )
    def create_instance(integration_id: str, settings: InstanceSettings):
        try:
            instance_id = integration_service.create_instance(
                integration_id, settings.to_dto()
            )
        except InstanceError as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
        if instance_id is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND)
        return {"id": instance_id}

    @router.put(
        "/integration-instances/{instance_id}", status_code=status.HTTP_204_NO_CONTENT
    )
    def update_instance(instance_id: str, settings: InstanceSettings):
        try:
            found = integration_service.update_instance(instance_id, settings.to_dto())
        except InstanceError as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
        if not found:
            raise HTTPException(status.HTTP_404_NOT_FOUND)

    @router.delete(
        "/integration-instances/{instance_id}", status_code=status.HTTP_204_NO_CONTENT
    )
    def delete_instance(instance_id: str):
        if not integration_service.delete_instance(instance_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND)

    return router
