#!/usr/bin/env bash
# Packages the backend as the binary that Tauri bundles as a sidecar
set -euo pipefail

UI="$(cd "$(dirname "$0")/.." && pwd)"
TARGET="${TAURI_ENV_TARGET_TRIPLE:-$(rustc -vV | sed -n 's/^host: //p')}"

OUTPUT="${SIDECAR_OUTPUT:-$UI/src-tauri/binaries}"

cd "$UI/../backend"
mkdir -p build "$OUTPUT"
# The app restarts the worker only when this changes
node -p "require('$UI/package.json').version" > build/VERSION
# LangChain loads providers by name, so PyInstaller can't detect them
uv run pyinstaller --noconfirm --onefile \
  --name "loom-code-backend-$TARGET" \
  --paths src \
  --collect-all deepeval \
  --add-data "$PWD/src/loom_code/core/sandbox/base.yaml:loom_code/core/sandbox" \
  --add-data "$PWD/src/loom_code/core/db/migrations:loom_code/core/db/migrations" \
  --add-data "$PWD/build/VERSION:loom_code" \
  --collect-submodules langchain_openai \
  --collect-submodules tiktoken_ext \
  --specpath build --workpath build \
  --distpath "$OUTPUT" \
  src/loom_code/main.py
cp build/VERSION "$OUTPUT/VERSION"
