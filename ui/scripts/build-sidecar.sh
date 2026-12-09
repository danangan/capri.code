#!/usr/bin/env bash
# Builds the Go backend as the binary that Tauri bundles as a sidecar
set -euo pipefail

UI="$(cd "$(dirname "$0")/.." && pwd)"
TARGET="${TAURI_ENV_TARGET_TRIPLE:-$(rustc -vV | sed -n 's/^host: //p')}"

OUTPUT="${SIDECAR_OUTPUT:-$UI/src-tauri/binaries}"
mkdir -p "$OUTPUT"
# The app restarts the worker only when this changes
node -p "require('$UI/package.json').version" > "$OUTPUT/VERSION"

# Tauri's target, which can differ from this Mac's when cross-compiling
case "$TARGET" in
  aarch64-apple-darwin) GOARCH=arm64 ;;
  x86_64-apple-darwin) GOARCH=amd64 ;;
  *) echo "build-sidecar.sh: unsupported target $TARGET" >&2; exit 1 ;;
esac
CLANG_ARCH=${GOARCH/amd64/x86_64}

# cgo, for SQLCipher. Apple's clang builds for either Mac architecture.
cd "$UI/../backend-go"
CGO_ENABLED=1 GOOS=darwin GOARCH=$GOARCH CC="clang -arch $CLANG_ARCH" \
  go build -trimpath -o "$OUTPUT/capri-backend-$TARGET" ./cmd/capri
