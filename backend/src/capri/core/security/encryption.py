import base64
import binascii
import secrets
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .private_file import create_private_file

KEY_BYTES = 32
NONCE_BYTES = 12
PREFIX = "gcm:v1:"


class DecryptionError(Exception):
    pass


class SecretCipher:
    """Encrypts secrets with a key derived from the key file and the salt in the DB.
    The salt isn't secret, so only the key file keeps the secrets safe."""

    def __init__(self, key: bytes, salt: bytes):
        derived = HKDF(SHA256(), KEY_BYTES, salt, info=b"user_config").derive(key)
        self._aead = AESGCM(derived)

    def encrypt(self, value: str) -> str:
        """AES-GCM as `gcm:v1:` and the nonce and ciphertext in unpadded base64url, as
        backend-go writes it."""
        nonce = secrets.token_bytes(NONCE_BYTES)
        sealed = nonce + self._aead.encrypt(nonce, value.encode(), None)
        return PREFIX + base64.urlsafe_b64encode(sealed).decode().rstrip("=")

    def decrypt(self, token: str) -> str:
        if not token.startswith(PREFIX):
            raise DecryptionError
        encoded = token.removeprefix(PREFIX)
        try:
            sealed = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
            nonce, ciphertext = sealed[:NONCE_BYTES], sealed[NONCE_BYTES:]
            return self._aead.decrypt(nonce, ciphertext, None).decode()
        except (binascii.Error, InvalidTag, ValueError) as e:
            raise DecryptionError from e


def database_key(database_path: Path) -> str:
    """SQLCipher's raw key, from the key file next to the DB. A raw key skips SQLCipher's
    key derivation, which would otherwise run on every connection."""
    key = load_or_create_key(database_path.with_suffix(".key"))
    derived = HKDF(SHA256(), KEY_BYTES, None, info=b"database").derive(key)
    return f"x'{derived.hex()}'"


def load_or_create_key(path: Path) -> bytes:
    create_private_file(path, secrets.token_bytes(KEY_BYTES))
    key = path.read_bytes()
    if len(key) != KEY_BYTES:
        raise ValueError(f"{path} is damaged: expected {KEY_BYTES} bytes")
    return key
