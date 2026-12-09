#!/usr/bin/env bash
set -euo pipefail

command -v cargo >/dev/null || { echo "Rust is required: https://rustup.rs" >&2; exit 1; }
command -v pnpm >/dev/null || { echo "pnpm is required: https://pnpm.io/installation" >&2; exit 1; }
command -v go >/dev/null || { echo "Go is required: https://go.dev/dl/" >&2; exit 1; }

cd "$(dirname "$0")/ui"
[ -x node_modules/.bin/tauri ] || pnpm install
# The app starts the API and worker
exec pnpm run app:dev
