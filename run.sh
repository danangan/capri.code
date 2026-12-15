#!/usr/bin/env bash
set -euo pipefail

command -v cargo >/dev/null || { echo "Rust is required: https://rustup.rs" >&2; exit 1; }
command -v pnpm >/dev/null || { echo "pnpm is required: https://pnpm.io/installation" >&2; exit 1; }
command -v uv >/dev/null || { echo "uv is required: https://docs.astral.sh/uv/" >&2; exit 1; }

cd "$(dirname "$0")/ui"
[ -x node_modules/.bin/tauri ] || pnpm install
# The app starts the API and worker
exec pnpm run app:dev
