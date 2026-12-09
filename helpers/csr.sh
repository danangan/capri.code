#!/usr/bin/env bash
# Creates an RSA key pair and a certificate signing request (CSR), e.g. for an
# Apple Developer certificate. Apple requires RSA 2048 with SHA-256.
# Usage: ./csr.sh <folder> <name> <email>
set -euo pipefail

if [[ $# -ne 3 ]]; then
  echo "Usage: $0 <folder> <name> <email>" >&2
  exit 1
fi

FOLDER="$1"
NAME="$2"
EMAIL="$3"

command -v openssl >/dev/null 2>&1 || { echo "openssl is required" >&2; exit 1; }

if [[ "$EMAIL" != *@*.* ]]; then
  echo "Invalid email: $EMAIL" >&2
  exit 1
fi

mkdir -p "$FOLDER"
KEY="$FOLDER/apple_cert.key"
PUB="$FOLDER/apple_cert.pub"
CSR="$FOLDER/apple_cert.csr"

for f in "$KEY" "$PUB" "$CSR"; do
  if [[ -e "$f" ]]; then
    echo "Refusing to overwrite $f" >&2
    exit 1
  fi
done

openssl genrsa -out "$KEY" 2048
chmod 600 "$KEY"
openssl rsa -in "$KEY" -pubout -out "$PUB"
openssl req -new -key "$KEY" -sha256 -out "$CSR" \
  -subj "/CN=$NAME/emailAddress=$EMAIL"

echo
echo "Private key: $KEY"
echo "Public key:  $PUB"
echo "CSR:         $CSR"
openssl req -in "$CSR" -noout -subject