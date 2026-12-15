from sqlalchemy import CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db.orm import Base


class SkillRow(Base):
    __tablename__ = "skills"
    __table_args__ = (CheckConstraint("enabled IN (0, 1)"),)

    name: Mapped[str] = mapped_column(primary_key=True)
    description: Mapped[str]
    content: Mapped[str]
    source: Mapped[str]
    """The file or URL it's from."""
    enabled: Mapped[bool] = mapped_column(server_default="1")
    updated_at: Mapped[str]
