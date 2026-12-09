#!/usr/bin/env bash
# Sets the app's version in ui/package.json, which the release checks the tag against,
# and in the Tauri crate and backend package, with their lockfiles.
set -euo pipefail

version=${1:?usage: bump-version.sh X.Y.Z[-prerelease]}
if [[ ! $version =~ ^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$ ]]; then
  echo "Not a semantic version: $version" >&2
  exit 1
fi

repo=$(git rev-parse --show-toplevel)

node -e '
const fs = require("fs")
const file = process.argv[1]
const pkg = JSON.parse(fs.readFileSync(file))
pkg.version = process.argv[2]
fs.writeFileSync(file, JSON.stringify(pkg, null, 2) + "\n")
' "$repo/ui/package.json" "$version"

# Only the first `version =`, which is [package]'s
perl -0pi -e "s/^version = \"[^\"]*\"/version = \"$version\"/m" "$repo/ui/src-tauri/Cargo.toml"
(cd "$repo/ui/src-tauri" && cargo update --workspace --offline --quiet)

# uv writes the PEP 440 form, such as 0.2.0b1 for 0.2.0-beta.1
if ! out=$(cd "$repo/backend" && uv version "$version" --no-sync 2>&1); then
  echo "$out" >&2
  exit 1
fi

git -C "$repo" diff --stat
