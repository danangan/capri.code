from sqlalchemy import CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db.orm import Base


class VariableRow(Base):
    __tablename__ = "variables"
    __table_args__ = (CheckConstraint("secret IN (0, 1)"),)

    name: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[str]
    """Encrypted if it's a secret."""
    secret: Mapped[bool]
    updated_at: Mapped[str]
