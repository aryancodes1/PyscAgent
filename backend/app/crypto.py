"""Encrypts everything personal before it reaches MongoDB (AES-256-GCM).

Each person has their own random key. That key is stored locked with ENCRYPTION_KEY,
so the database alone is unreadable, and deleting an account destroys the only key
to its data.
"""

import base64
import hashlib
import hmac
import json
import os
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class Vault:
    def __init__(self, encoded_key: str):
        try:
            self._master = base64.urlsafe_b64decode(encoded_key)
        except ValueError:
            self._master = b""
        if len(self._master) != 32:
            raise RuntimeError(
                "ENCRYPTION_KEY in backend/.env is missing or wrong. ./start.sh creates one, or run: "
                "python -c 'import os,base64; print(base64.urlsafe_b64encode(os.urandom(32)).decode())'"
            )

    def lookup(self, email: str) -> str:
        """A fixed code for finding an account without storing the address in the clear."""
        return hmac.new(self._master, b"email:" + email.encode(), hashlib.sha256).hexdigest()

    def ticket(self, data: dict) -> str:
        """A sealed note to ourselves that others can carry but not read or change."""
        return base64.urlsafe_b64encode(lock(self._master, data, "ticket")).decode()

    def read_ticket(self, ticket: str) -> dict | None:
        try:
            return open_(self._master, base64.urlsafe_b64decode(ticket), "ticket")
        except (ValueError, InvalidTag):
            return None

    def new_key(self, user_id: str) -> tuple[bytes, bytes]:
        key = AESGCM.generate_key(256)
        return key, seal(self._master, key, f"key:{user_id}")

    def unlock(self, locked: bytes, user_id: str) -> bytes:
        return unseal(self._master, locked, f"key:{user_id}")


def seal(key: bytes, data: bytes, place: str) -> bytes:
    """`place` ties the result to where it is stored, so it can't be moved to another record."""
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, data, place.encode())


def unseal(key: bytes, data: bytes, place: str) -> bytes:
    return AESGCM(key).decrypt(data[:12], data[12:], place.encode())


def lock(key: bytes, value: Any, place: str) -> bytes:
    return seal(key, json.dumps(value, ensure_ascii=False).encode(), place)


def open_(key: bytes, data: bytes, place: str) -> Any:
    return json.loads(unseal(key, data, place))
