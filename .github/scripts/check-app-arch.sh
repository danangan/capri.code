#!/usr/bin/env bash
# Checks that every executable in the built app is for one architecture:
#   check-app-arch.sh <target> <lipo arch>
set -euo pipefail

for file in "ui/src-tauri/target/$1/release/bundle/macos/Capri.app/Contents/MacOS/"*; do
  archs=$(lipo -archs "$file")
  echo "$file: $archs"
  [ "$archs" = "$2" ]
done
