"""Password hashing with scrypt from the Python standard library (no extra dependency).

Format: scrypt$N$r$p$salt_b64$hash_b64"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os

N, R, P = 2 ** 14, 8, 1


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=N, r=R, p=P, dklen=32)
    return "scrypt${}${}${}${}${}".format(N, R, P, base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, hash_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        salt, expected = base64.b64decode(salt_b64), base64.b64decode(hash_b64)
        dk = hashlib.scrypt(password.encode(), salt=salt, n=int(n), r=int(r), p=int(p), dklen=len(expected))
        return hmac.compare_digest(dk, expected)
    except Exception:  # noqa: BLE001
        return False


def password_problems(password: str) -> list[str]:
    out = []
    if len(password) < 10:
        out.append("at least 10 characters")
    if not any(c.islower() for c in password) or not any(c.isupper() for c in password):
        out.append("upper and lower case letters")
    if not any(c.isdigit() for c in password):
        out.append("a digit")
    return out
