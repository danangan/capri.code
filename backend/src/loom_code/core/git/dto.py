from pydantic import BaseModel


class Repository(BaseModel):
    full_name: str
    default_branch: str
