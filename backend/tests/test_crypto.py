import pytest
from cryptography.fernet import Fernet, InvalidToken

from app import crypto


def test_encrypt_decrypt_roundtrip(monkeypatch):
    key = Fernet.generate_key().decode()
    monkeypatch.setattr(crypto.settings, "encryption_key", key)
    blob = crypto.encrypt("hello@example.com")
    assert isinstance(blob, bytes)
    assert crypto.decrypt(blob) == "hello@example.com"


def test_decrypt_with_wrong_key_raises(monkeypatch):
    k1 = Fernet.generate_key().decode()
    monkeypatch.setattr(crypto.settings, "encryption_key", k1)
    blob = crypto.encrypt("secret")

    k2 = Fernet.generate_key().decode()
    monkeypatch.setattr(crypto.settings, "encryption_key", k2)
    with pytest.raises(InvalidToken):
        crypto.decrypt(blob)


def test_missing_key_raises(monkeypatch):
    monkeypatch.setattr(crypto.settings, "encryption_key", "")
    with pytest.raises(RuntimeError, match="encryption_key"):
        crypto.encrypt("x")
