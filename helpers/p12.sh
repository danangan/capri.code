#!/usr/bin/env bash
# Bundles an Apple certificate (.crt/.cer, DER or PEM) and its private key into
# a .p12 for Keychain Access / codesign. Prompts for the export password.
# Usage: ./p12.sh <crt> <private-key> [output.p12]
set -euo pipefail

if [[ $# -lt 2 || $# -gt 3 ]]; then
  echo "Usage: $0 <crt> <private-key> [output.p12]" >&2
  exit 1
fi

CRT="$1"
KEY="$2"
OUT="${3:-${CRT%.*}.p12}"

command -v openssl >/dev/null 2>&1 || { echo "openssl is required" >&2; exit 1; }

for f in "$CRT" "$KEY"; do
  if [[ ! -f "$f" ]]; then
    echo "No such file: $f" >&2
    exit 1
  fi
done

if [[ -e "$OUT" ]]; then
  echo "Refusing to overwrite $OUT" >&2
  exit 1
fi

# Apple downloads are DER; accept PEM too
PEM="$(mktemp)"
trap 'rm -f "$PEM"' EXIT
if ! openssl x509 -inform DER -in "$CRT" -out "$PEM" 2>/dev/null; then
  openssl x509 -inform PEM -in "$CRT" -out "$PEM"
fi

# Catch a certificate/key mismatch before export
if [[ "$(openssl x509 -in "$PEM" -noout -modulus)" != \
      "$(openssl rsa -in "$KEY" -noout -modulus 2>/dev/null)" ]]; then
  echo "Certificate and private key do not match" >&2
  exit 1
fi

openssl pkcs12 -export -out "$OUT" -inkey "$KEY" -in "$PEM"

echo
echo "Created: $OUT"