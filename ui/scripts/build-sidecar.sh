#!/usr/bin/env bash
# Builds the Go backend as the binary that Tauri bundles as a sidecar
set -euo pipefail

UI="$(cd "$(dirname "$0")/.." && pwd)"
TARGET="${TAURI_ENV_TARGET_TRIPLE:-$(rustc -vV | sed -n 's/^host: //p')}"

OUTPUT="${SIDECAR_OUTPUT:-$UI/src-tauri/binaries}"
mkdir -p "$OUTPUT"
# The app restarts the worker only when this changes
node -p "require('$UI/package.json').version" > "$OUTPUT/VERSION"

# cgo, for SQLCipher
cd "$UI/../backend-go"
CGO_ENABLED=1 go build -trimpath -o "$OUTPUT/capri-backend-$TARGET" ./cmd/capri
