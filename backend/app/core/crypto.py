"""Symmetric encryption for secrets we must store (Gmail refresh tokens).

Fernet = AES-128-CBC + HMAC-SHA256: confidential and tamper-evident. A database
leak alone doesn't expose the tokens; the key lives in the environment.
"""

import base64
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import get_settings


@lru_cache
def _fernet() -> Fernet:
    settings = get_settings()
    secret = (settings.token_encryption_key or settings.secret_key).get_secret_value().encode()
    # HKDF turns any secret string into a proper 32-byte key, and the `info` label keeps
    # this key different from the JWT signing key even when both come from SECRET_KEY.
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"careerpilot-token-encryption").derive(
        secret
    )
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt(ciphertext: str) -> str | None:
    """Return the plaintext, or None if the key changed or the value was tampered with."""
    try:
        return _fernet().decrypt(ciphertext.encode()).decode()
    except InvalidToken:
        return None
