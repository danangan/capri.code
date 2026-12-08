from sqlalchemy import CheckConstraint, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db.orm import Base, JSONText


class InstanceRow(Base):
    __tablename__ = "integration_instances"
    __table_args__ = (
        CheckConstraint("status IN ('enabled', 'disabled')"),
        CheckConstraint("json_valid(secrets)"),
        CheckConstraint("json_valid(static)"),
        UniqueConstraint("integration_id", "slug"),
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    integration_id: Mapped[str]
    name: Mapped[str]
    slug: Mapped[str]
    status: Mapped[str]
    secrets: Mapped[dict[str, str]] = mapped_column(JSONText)
    static: Mapped[dict[str, str]] = mapped_column(JSONText)
    created_at: Mapped[str]
    updated_at: Mapped[str]
