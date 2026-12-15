from sqlalchemy import delete, select, update
from sqlalchemy.dialects.sqlite import insert

from ..db.orm import now
from ..db.store import BaseStore, rows_changed
from .db_models import SkillRow
from .dto import Skill, SkillUpdate


class SkillStore(BaseStore):
    def list_skills(self) -> list[Skill]:
        """Sorted by name."""
        with self._session() as session:
            rows = session.scalars(select(SkillRow).order_by(SkillRow.name)).all()
        return [Skill.model_validate(row, from_attributes=True) for row in rows]

    def list_enabled(self) -> list[Skill]:
        return [skill for skill in self.list_skills() if skill.enabled]

    def save(self, name: str, skill: SkillUpdate):
        """Replaces the one with the same name, if there is one, but doesn't change
        whether it's enabled."""
        statement = insert(SkillRow).values(
            name=name,
            description=skill.description,
            content=skill.content,
            source=skill.source,
            updated_at=now(),
        )
        with self._session() as session:
            session.execute(
                statement.on_conflict_do_update(
                    index_elements=[SkillRow.name],
                    set_={
                        "description": statement.excluded.description,
                        "content": statement.excluded.content,
                        "source": statement.excluded.source,
                        "updated_at": statement.excluded.updated_at,
                    },
                )
            )

    def set_enabled(self, name: str, enabled: bool) -> bool:
        """Returns False if it doesn't exist."""
        with self._session() as session:
            statement = (
                update(SkillRow).where(SkillRow.name == name).values(enabled=enabled)
            )
            return rows_changed(session, statement) > 0

    def delete(self, name: str) -> bool:
        """Returns False if it doesn't exist."""
        with self._session() as session:
            statement = delete(SkillRow).where(SkillRow.name == name)
            return rows_changed(session, statement) > 0
