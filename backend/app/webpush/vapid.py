"""VAPID keypair generation + encrypted storage in the settings k/v table.

Storage format (since phase-6-hotfix):
- `vapid_public`  : raw 65-byte uncompressed EC point, base64url-encoded, no padding.
- `vapid_private`: raw 32-byte EC private scalar, base64url-encoded, no padding,
  Fernet-encrypted, then standard-base64 encoded for TEXT storage.

Why the raw scalar (not PEM/PKCS8): pywebpush passes a string `vapid_private_key`
to `py_vapid.Vapid.from_string`, which tries `b64urldecode` and falls through
to `from_der` — it does not understand PKCS8 PEM. The 32-byte raw scalar is
the format Vapid.from_raw expects and is what every VAPID tutorial ships.

Legacy DBs holding a PKCS8 PEM are silently migrated in-place the next time
`ensure_vapid_keys` runs (keypair is preserved, so existing subscriptions
remain valid).
"""
from __future__ import annotations

import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app.crypto import decrypt, encrypt
from app.db import connect


def _b64url_nopad(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


async def _read_setting(key: str) -> str | None:
    async with connect() as c:
        row = await (await c.execute(
            "SELECT value FROM settings WHERE key=?", (key,)
        )).fetchone()
    return row["value"] if row else None


async def _write_setting(key: str, value: str) -> None:
    async with connect() as c:
        await c.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        await c.commit()


def _priv_raw_from_key(private_key: ec.EllipticCurvePrivateKey) -> bytes:
    return private_key.private_numbers().private_value.to_bytes(32, "big")


def _pub_b64url_from_key(private_key: ec.EllipticCurvePrivateKey) -> str:
    n = private_key.public_key().public_numbers()
    pub_bytes = b"\x04" + n.x.to_bytes(32, "big") + n.y.to_bytes(32, "big")
    return _b64url_nopad(pub_bytes)


async def _migrate_legacy_pem_if_any() -> None:
    """If the stored private key is a PKCS8 PEM, re-encode as raw 32-byte base64url.

    Keypair unchanged — subscriptions minted against the old public key stay valid.
    """
    enc_b64 = await _read_setting("vapid_private")
    if not enc_b64:
        return
    plaintext = decrypt(base64.b64decode(enc_b64))
    if not plaintext.startswith("-----BEGIN"):
        return
    key = serialization.load_pem_private_key(plaintext.encode("ascii"), password=None)
    if not isinstance(key, ec.EllipticCurvePrivateKey):
        return
    priv_b64url = _b64url_nopad(_priv_raw_from_key(key))
    await _write_setting(
        "vapid_private",
        base64.b64encode(encrypt(priv_b64url)).decode("ascii"),
    )


async def ensure_vapid_keys() -> str:
    """Generate + persist the VAPID keypair on first call. Idempotent.

    Returns the public key as base64url (no padding).
    """
    await _migrate_legacy_pem_if_any()

    existing_pub = await _read_setting("vapid_public")
    existing_priv = await _read_setting("vapid_private")
    if existing_pub and existing_priv:
        return existing_pub

    private_key = ec.generate_private_key(ec.SECP256R1())
    priv_b64url = _b64url_nopad(_priv_raw_from_key(private_key))
    pub_b64 = _pub_b64url_from_key(private_key)

    async with connect() as c:
        await c.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            ("vapid_public", pub_b64),
        )
        await c.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            ("vapid_private", base64.b64encode(encrypt(priv_b64url)).decode("ascii")),
        )
        await c.commit()
    return pub_b64


async def get_public_key() -> str | None:
    return await _read_setting("vapid_public")


async def get_private_key_b64url() -> str:
    """Return the raw 32-byte EC private scalar, base64url-encoded, no padding.

    This is the format pywebpush's `vapid_private_key` accepts via
    `py_vapid.Vapid.from_string → from_raw`.
    """
    enc_b64 = await _read_setting("vapid_private")
    if not enc_b64:
        raise RuntimeError("vapid_private not initialised — call ensure_vapid_keys() first")
    return decrypt(base64.b64decode(enc_b64))
