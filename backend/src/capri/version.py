import os
from pathlib import Path

_FILE = Path(__file__).with_name("VERSION")


def get_version() -> str | None:
    """CAPRI_VERSION, which the app sets, or the VERSION file that only packaged builds
    have, see ui/scripts/build-sidecar.sh."""
    if version := os.environ.get("CAPRI_VERSION", "").strip():
        return version
    return _FILE.read_text().strip() if _FILE.exists() else None
