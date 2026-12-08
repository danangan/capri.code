from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, status
from pydantic import BaseModel, Field, SecretStr

from ...variables.dto import Variable
from ...variables.service import VariableNotFoundError, VariableService

VariableName = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]*$", max_length=100)]
VariablePath = Annotated[VariableName, Path(examples=["JIRA_API_TOKEN"])]


class VariableUpdate(BaseModel):
    # Hidden when logged, even if it isn't a secret
    value: Annotated[SecretStr, Field(min_length=1, max_length=20_000)]
    secret: bool

    def to_dto(self) -> Variable:
        return Variable(self.value.get_secret_value(), self.secret)


class VariablePublic(BaseModel):
    name: str
    value: str | None = Field(description="null for a secret")
    secret: bool
    updated_at: str


def create_variable_router(variable_service: VariableService) -> APIRouter:
    router = APIRouter(prefix="/variables")

    @router.get("", response_model=list[VariablePublic])
    def list_variables():
        return variable_service.list_variables()

    @router.put("/{name}", status_code=status.HTTP_204_NO_CONTENT)
    def save_variable(name: VariablePath, update: VariableUpdate):
        variable_service.save(name, update.to_dto())

    @router.delete("/{name}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_variable(name: VariablePath):
        try:
            variable_service.delete(name)
        except VariableNotFoundError:
            raise HTTPException(status.HTTP_404_NOT_FOUND) from None

    return router
