from .dto import ExtractionResult, Skill, SkillImportError, SkillUpdate, SourceFile
from .extractor import SkillExtractor
from .github import fetch_files
from .store import SkillStore


class SkillNotFoundError(Exception):
    pass


class SkillService:
    """Saved skills, and finding new ones in files. Raises SkillImportError when the
    files or the LLM server can't be used."""

    def __init__(self, skill_store: SkillStore, skill_extractor: SkillExtractor):
        self._skill_store = skill_store
        self._skill_extractor = skill_extractor

    def list_skills(self) -> list[Skill]:
        """Sorted by name."""
        return self._skill_store.list_skills()

    def extract_from_files(self, files: list[SourceFile]) -> ExtractionResult:
        """Doesn't save them, so that the user can review them first."""
        return self._skill_extractor.extract(files)

    def extract_from_github(self, url: str) -> ExtractionResult:
        """Doesn't save them, so that the user can review them first."""
        files, problems = fetch_files(url)
        if not files:
            raise SkillImportError("; ".join(problems[:3]))
        result = self._skill_extractor.extract(files)
        result.problems = [*problems, *result.problems]
        return result

    def save(self, name: str, skill: SkillUpdate):
        """Replaces the one with the same name, but not whether it's enabled."""
        self._skill_store.save(name, skill)

    def set_enabled(self, name: str, enabled: bool):
        if not self._skill_store.set_enabled(name, enabled):
            raise SkillNotFoundError

    def delete(self, name: str):
        if not self._skill_store.delete(name):
            raise SkillNotFoundError
