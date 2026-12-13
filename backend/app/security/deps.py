"""FastAPI dependencies: current user + permission guards."""
from __future__ import annotations

from fastapi import Depends, Header

from app.core.errors import Forbidden, Unauthorized
from app.repositories import repo
from app.security.permissions import has_perm
from app.security.tokens import decode_token


def current_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise Unauthorized("Authentication required.")
    claims = decode_token(authorization.split(" ", 1)[1].strip())
    user = repo("users").get(claims["sub"])
    if not user or not user.get("active", False):
        raise Unauthorized("Account not found or deactivated.")
    user["_jti"] = claims["jti"]
    return user


def require(perm: str):
    def dep(user: dict = Depends(current_user)) -> dict:
        if not has_perm(user["role"], perm):
            raise Forbidden(f"Your role ({user['role']}) lacks the '{perm}' permission.")
        return user

    return dep
