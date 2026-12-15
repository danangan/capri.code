from sqlalchemy.orm import Mapped, mapped_column

from ..db.orm import Base


class AgentSecretRow(Base):
    __tablename__ = "agent_secrets"

    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)
    description: Mapped[str]
    value: Mapped[str]
    """Encrypted."""
    created_at: Mapped[str]
    updated_at: Mapped[str]
