"""Encryption of user-supplied secrets (provider API keys) at rest — ADR-012.

AES-256-GCM with a random 96-bit nonce per secret. The associated data binds a ciphertext to
its owner and provider, so a ciphertext copied to another user's row fails to decrypt.
Stored format: ``v1`` + nonce (12 bytes) + ciphertext-and-tag.
"""

from __future__ import annotations

import base64
import binascii
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from forge.core.config import Settings

_VERSION = b"v1"
_NONCE = 12


class SecretsError(RuntimeError):
    """Encryption is not configured, or a ciphertext is invalid for this context."""


def _cipher(settings: Settings) -> AESGCM:
    raw = settings.credential_encryption_key
    if raw is None or not raw.get_secret_value():
        raise SecretsError(
            "CREDENTIAL_ENCRYPTION_KEY is not set; generate one with "
            "`python -c 'import os,base64;print(base64.b64encode(os.urandom(32)).decode())'`"
        )
    try:
        key = base64.b64decode(raw.get_secret_value(), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise SecretsError("CREDENTIAL_ENCRYPTION_KEY is not valid base64") from exc
    if len(key) != 32:
        raise SecretsError("CREDENTIAL_ENCRYPTION_KEY must decode to 32 bytes")
    return AESGCM(key)


def encrypt(settings: Settings, plaintext: str, context: str) -> bytes:
    nonce = os.urandom(_NONCE)
    return _VERSION + nonce + _cipher(settings).encrypt(nonce, plaintext.encode(), context.encode())


def decrypt(settings: Settings, blob: bytes, context: str) -> str:
    if not blob.startswith(_VERSION) or len(blob) < len(_VERSION) + _NONCE + 16:
        raise SecretsError("unknown ciphertext format")
    nonce = blob[len(_VERSION) : len(_VERSION) + _NONCE]
    body = blob[len(_VERSION) + _NONCE :]
    try:
        return _cipher(settings).decrypt(nonce, body, context.encode()).decode()
    except InvalidTag as exc:
        raise SecretsError("ciphertext does not match its key or context") from exc


def key_hint(secret: str) -> str:
    """Last four characters only, for display ("…abcd")."""
    return secret[-4:] if len(secret) >= 12 else ""
