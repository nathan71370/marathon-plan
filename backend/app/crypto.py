"""Fernet wrapper for credential encryption."""
from cryptography.fernet import Fernet

from app.settings import settings


def _fernet() -> Fernet:
    key = settings.encryption_key
    if not key:
        raise RuntimeError(
            "encryption_key (MARATHON_ENCRYPTION_KEY) is not set; cannot encrypt/decrypt"
        )
    return Fernet(key.encode() if isinstance(key, str) else key)


def encrypt(plaintext: str) -> bytes:
    return _fernet().encrypt(plaintext.encode("utf-8"))


def decrypt(blob: bytes) -> str:
    return _fernet().decrypt(blob).decode("utf-8")
