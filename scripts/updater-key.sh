#!/usr/bin/env bash
# Creates the key pair that signs app updates: the private key for the
# TAURI_SIGNING_PRIVATE_KEY secret, and the public key for tauri.conf.json's
# plugins.updater.pubkey. Prompts for the key's password.
# Usage: ./updater-key.sh [output.key]
set -euo pipefail

if [[ $# -gt 1 ]]; then
  echo "Usage: $0 [output.key]" >&2
  exit 1
fi

SCRIPTS="$(cd "$(dirname "$0")" && pwd)"
OUT="$(cd "$(dirname "${1:-$SCRIPTS/capri-updater.key}")" && pwd)/$(basename "${1:-capri-updater.key}")"

command -v pnpm >/dev/null 2>&1 || { echo "pnpm is required" >&2; exit 1; }

# A new key can't verify updates signed with the old one, so never replace it here
for f in "$OUT" "$OUT.pub"; do
  if [[ -e "$f" ]]; then
    echo "Refusing to overwrite $f" >&2
    exit 1
  fi
done

(cd "$SCRIPTS/../ui" && pnpm -s tauri signer generate --write-keys "$OUT")

echo
echo "Created: $OUT and $OUT.pub"
echo "Next:"
echo "  gh secret set TAURI_SIGNING_PRIVATE_KEY < \"$OUT\""
echo "  gh secret set TAURI_SIGNING_PRIVATE_KEY_PASSWORD"
echo "  Put the contents of $OUT.pub in ui/src-tauri/tauri.conf.json as plugins.updater.pubkey"
