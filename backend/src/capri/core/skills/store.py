from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.sqlite import insert

from ..db.orm import now
from ..db.store import BaseStore, rows_changed
from .db_models import SkillFolderRow, SkillRow
from .dto import Skill, SkillFolder


class SkillStore(BaseStore):
    def list_skills(self) -> list[Skill]:
        """Sorted by name."""
        with self._session() as session:
            rows = session.scalars(select(SkillRow).order_by(SkillRow.name)).all()
            return [_skill(row) for row in rows]

    def list_folders(self) -> list[SkillFolder]:
        """In the order they were added, with each one's skill count and what its last
        scan left out."""
        with self._session() as session:
            rows = session.scalars(
                select(SkillFolderRow).order_by(
                    SkillFolderRow.added_at, SkillFolderRow.path
                )
            ).all()
            counts = {
                folder: count
                for folder, count in session.execute(
                    select(SkillRow.folder, func.count()).group_by(SkillRow.folder)
                )
            }
            return [
                SkillFolder(
                    path=row.path,
                    added_at=row.added_at,
                    skill_count=counts.get(row.path, 0),
                    problems=row.problems or [],
                )
                for row in rows
            ]

    def get_folder(self, path: str) -> SkillFolder | None:
        return next((f for f in self.list_folders() if f.path == path), None)

    def add_folder(self, path: str):
        """Does nothing if it's already there."""
        with self._session() as session:
            session.execute(
                insert(SkillFolderRow)
                .values(path=path, added_at=now(), problems=[])
                .on_conflict_do_nothing(index_elements=["path"])
            )

    def remove_folder(self, path: str) -> bool:
        """Removes its skills too. False if it isn't there."""
        with self._transaction() as session:
            session.execute(delete(SkillRow).where(SkillRow.folder == path))
            return (
                rows_changed(
                    session, delete(SkillFolderRow).where(SkillFolderRow.path == path)
                )
                > 0
            )

    def clear_folder_skills(self, folder: str):
        """So a rescan can index every folder from scratch before adding any back. Keeps
        what the last scan left out."""
        with self._session() as session:
            session.execute(delete(SkillRow).where(SkillRow.folder == folder))

    def index_folder(
        self, folder: str, found: list[Skill], problems: list[str]
    ) -> list[str]:
        """Makes `found` the folder's skills, each seen now, and records what the scan
        left out. A name another folder already has stays with that folder, and is left
        out too. Returns everything left out."""
        seen = now()
        left_out = list(problems)
        with self._transaction() as session:
            session.execute(delete(SkillRow).where(SkillRow.folder == folder))
            for skill in found:
                other = session.get(SkillRow, skill.name)
                if other is not None:
                    left_out.append(
                        f"{skill.location}: {skill.name} is already the name of {other.location}"
                    )
                    continue
                session.add(
                    SkillRow(
                        name=skill.name,
                        description=skill.description,
                        location=skill.location,
                        folder=folder,
                        last_seen_at=seen,
                    )
                )
                session.flush()
            session.execute(
                update(SkillFolderRow)
                .where(SkillFolderRow.path == folder)
                .values(problems=left_out)
            )
        return left_out


def _skill(row: SkillRow) -> Skill:
    return Skill(
        name=row.name,
        description=row.description,
        location=row.location,
        folder=row.folder,
        last_seen_at=row.last_seen_at,
    )
