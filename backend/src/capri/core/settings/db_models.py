from sqlalchemy import CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db.orm import Base, JSONText


class UserConfigRow(Base):
    """The only row."""

    __tablename__ = "user_config"
    __table_args__ = (CheckConstraint("id = 1"), CheckConstraint("json_valid(config)"))

    id: Mapped[int] = mapped_column(primary_key=True)
    config: Mapped[dict] = mapped_column(JSONText)
    updated_at: Mapped[str]
