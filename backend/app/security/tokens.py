"""JWT creation/verification. Each token carries a jti that is stored in `sessions`, so logout and
user deactivation revoke access immediately (server-side session handling)."""
from __future__ import annotations

from datetime import timedelta

import jwt

from app.config import get_settings
from app.core.errors import Unauthorized
from app.repositories import repo
from app.utils.helpers import new_id, utcnow

ALGO = "HS256"


def _secret() -> str:
    s = get_settings().jwt_secret
    if len(s) < 32:
        raise Unauthorized("Server is misconfigured: JWT_SECRET must be set to at least 32 characters (see .env.example).")
    return s


def issue_token(user: dict) -> tuple[str, dict]:
    s = get_settings()
    jti = new_id()
    now = utcnow()
    exp = now + timedelta(minutes=s.jwt_expire_minutes)
    token = jwt.encode({"sub": user["_id"], "role": user["role"], "jti": jti, "iat": int(now.timestamp()), "exp": int(exp.timestamp())}, _secret(), algorithm=ALGO)
    repo("sessions").insert({"jti": jti, "user_id": user["_id"], "expires_at": exp, "revoked": False})
    return token, {"jti": jti, "expires_at": exp.isoformat()}


def decode_token(token: str) -> dict:
    try:
        claims = jwt.decode(token, _secret(), algorithms=[ALGO])
    except jwt.ExpiredSignatureError as e:
        raise Unauthorized("Session expired. Please sign in again.") from e
    except jwt.PyJWTError as e:
        raise Unauthorized("Invalid token.") from e
    sess = repo("sessions").find_one({"jti": claims.get("jti")})
    if not sess or sess.get("revoked"):
        raise Unauthorized("Session has been revoked. Please sign in again.")
    return claims


def revoke(jti: str) -> None:
    repo("sessions").col.update_one({"jti": jti}, {"$set": {"revoked": True}})


def revoke_all_for_user(user_id: str) -> None:
    repo("sessions").col.update_many({"user_id": user_id}, {"$set": {"revoked": True}})
