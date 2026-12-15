import os
import stat

from .dto import FolderNotFoundError, InvalidFolderError, ScanResult, Skill, SkillFolder
from .scanner import scan_folder
from .store import SkillStore


class SkillService:
    """Indexes the skills in the folders the user picked. Only their names,
    descriptions and locations are stored: the agent reads a skill's file when it loads
    it."""

    def __init__(self, store: SkillStore):
        self._store = store

    def list_skills(self) -> list[Skill]:
        return self._store.list_skills()

    def list_folders(self) -> list[SkillFolder]:
        return self._store.list_folders()

    def add_folder(self, path: str) -> ScanResult:
        """Indexes it. Adding one that's there already indexes it again."""
        if not os.path.isabs(path):
            raise InvalidFolderError("Give the folder's full path")
        path = os.path.normpath(path)
        try:
            mode = os.stat(path).st_mode
        except OSError as error:
            raise InvalidFolderError(f"The folder can't be opened: {error}") from error
        if not stat.S_ISDIR(mode):
            raise InvalidFolderError("That's a file, not a folder")
        self._store.add_folder(path)
        return self._index(path)

    def remove_folder(self, path: str):
        if not self._store.remove_folder(path):
            raise FolderNotFoundError

    def rescan(self) -> list[ScanResult]:
        """Indexes every folder again, in the order they were added, so the first one
        keeps a name two folders use."""
        folders = self._store.list_folders()
        # Clear every folder first, so a name only moves to a later folder if the
        # earlier one dropped it
        for folder in folders:
            self._store.clear_folder_skills(folder.path)
        return [self._index(folder.path) for folder in folders]

    def _index(self, path: str) -> ScanResult:
        if os.path.isdir(path):
            found, problems = scan_folder(path)
        else:
            found, problems = [], [f"{path}: the folder is gone or can't be opened"]
        left_out = self._store.index_folder(path, found, problems)
        folder = self._store.get_folder(path)
        if folder is None:
            raise FolderNotFoundError
        return ScanResult(folder=folder, problems=left_out)
