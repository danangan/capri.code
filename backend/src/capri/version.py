from pathlib import Path

_FILE = Path(__file__).with_name("VERSION")

# Only packaged builds have the file, see ui/scripts/build-sidecar.sh
VERSION = _FILE.read_text().strip() if _FILE.exists() else None
