from sqlalchemy import CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db.orm import Base


class ApiIntegrationRow(Base):
    __tablename__ = "api_integrations"
    __table_args__ = (CheckConstraint("auth_method IN ('bearer_token')"),)

    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)
    description: Mapped[str]
    auth_method: Mapped[str]
    base_url: Mapped[str]
    """Without a trailing slash. The secret is only sent to URLs under it."""
    secret: Mapped[str]
    """Encrypted."""
    created_at: Mapped[str]
    updated_at: Mapped[str]
