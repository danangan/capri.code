import os
import tempfile
from pathlib import Path


def create_private_file(path: Path, data: bytes):
    """Creates a file that only the current user can read. Does nothing if it exists."""
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    # Several processes can get here. Linking a complete file never overwrites
    # another's or lets it read a partial one. mkstemp makes it private.
    fd, temp_path = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(data)
        os.link(temp_path, path)
    except FileExistsError:
        pass
    finally:
        os.unlink(temp_path)
