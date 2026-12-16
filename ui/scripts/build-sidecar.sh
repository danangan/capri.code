#!/usr/bin/env bash
# Packages the Python backend as the binary that Tauri bundles as a sidecar
set -euo pipefail

UI="$(cd "$(dirname "$0")/.." && pwd)"
TARGET="${TAURI_ENV_TARGET_TRIPLE:-$(rustc -vV | sed -n 's/^host: //p')}"
OUTPUT="${SIDECAR_OUTPUT:-$UI/src-tauri/binaries}"

# PyInstaller builds for the Python that runs it, and some dependencies have no wheels
# for the other Mac architecture, so it can't cross-compile
case "$TARGET" in
  aarch64-apple-darwin) ARCH=arm64 ;;
  x86_64-apple-darwin) ARCH=x86_64 ;;
  *) echo "build-sidecar.sh: unsupported target $TARGET" >&2; exit 1 ;;
esac
if [ "$(uname -m)" != "$ARCH" ]; then
  echo "build-sidecar.sh: build $TARGET on a $ARCH Mac" >&2
  exit 1
fi

cd "$UI/../backend"
BUILD="$PWD/build"
mkdir -p "$BUILD" "$OUTPUT"
# The app restarts the workers only when this changes
node -p "require('$UI/package.json').version" > "$BUILD/VERSION"
SRC="$PWD/src/capri"

uv sync --quiet --frozen
# LangChain loads providers by name, so PyInstaller can't find them
uv run --frozen pyinstaller --noconfirm --onefile --log-level WARN \
  --name "capri-backend-$TARGET" \
  --paths src \
  --add-data "$SRC/core/sandbox/base.yaml:capri/core/sandbox" \
  --add-data "$SRC/core/agent/prompts/*.txt:capri/core/agent/prompts" \
  --add-data "$SRC/core/agent/tools/definitions.json:capri/core/agent/tools" \
  --add-data "$BUILD/VERSION:capri" \
  --collect-submodules langchain_openai \
  --collect-submodules tiktoken_ext \
  --specpath "$BUILD" --workpath "$BUILD" \
  --distpath "$OUTPUT" \
  src/capri/main.py
cp "$BUILD/VERSION" "$OUTPUT/VERSION"
