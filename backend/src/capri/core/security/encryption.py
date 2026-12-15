import base64
import secrets
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .private_file import create_private_file

KEY_BYTES = 32


class DecryptionError(Exception):
    pass


class SecretCipher:
    """Encrypts secrets with a key derived from the key file and the salt in the DB.
    The salt isn't secret, so only the key file keeps the secrets safe."""

    def __init__(self, key: bytes, salt: bytes):
        derived = HKDF(SHA256(), KEY_BYTES, salt, info=b"user_config").derive(key)
        self._fernet = Fernet(base64.urlsafe_b64encode(derived))

    def encrypt(self, value: str) -> str:
        return self._fernet.encrypt(value.encode()).decode()

    def decrypt(self, token: str) -> str:
        try:
            return self._fernet.decrypt(token).decode()
        except InvalidToken as e:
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
