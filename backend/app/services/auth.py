"""Users, login, sessions, initial admin setup."""
from __future__ import annotations

import hmac

from app.config import get_settings
from app.core.errors import Conflict, Forbidden, NotFound, Unauthorized, ValidationFailed
from app.repositories import repo
from app.security.audit import audit
from app.security.passwords import hash_password, password_problems, verify_password
from app.security.permissions import ROLE_PERMS, perms_for
from app.security.tokens import issue_token, revoke, revoke_all_for_user
from app.utils.helpers import utcnow

MAX_FAILED = 5


def public_user(u: dict) -> dict:
    return {"id": u["_id"], "username": u["username"], "full_name": u.get("full_name"), "role": u["role"], "active": u.get("active", True),
            "email": u.get("email"), "organisation": u.get("organisation"), "created_at": u.get("created_at"),
            "last_login_at": u.get("last_login_at"), "permissions": perms_for(u["role"])}


def setup_status() -> dict:
    return {"needs_setup": repo("users").count({"role": "admin"}) == 0,
            "setup_token_configured": bool(get_settings().setup_token)}


def initial_admin_setup(setup_token: str, username: str, password: str, full_name: str | None = None) -> dict:
    """One-time creation of the first administrator. Requires the SETUP_TOKEN from the server's .env, so a
    stranger who reaches the port cannot claim the admin account. Disabled once any admin exists."""
    cfg = get_settings()
    if repo("users").count({"role": "admin"}) > 0:
        raise Forbidden("Initial setup already completed.")
    if not cfg.setup_token or len(cfg.setup_token) < 12:
        raise Forbidden("SETUP_TOKEN is not configured (>= 12 chars) in the server environment.")
    if not hmac.compare_digest(setup_token or "", cfg.setup_token):
        audit(None, "setup.bad_token")
        raise Forbidden("Invalid setup token.")
    return create_user(None, username, password, "admin", full_name, _bootstrap=True)


def create_user(actor: dict | None, username: str, password: str, role: str, full_name: str | None = None,
                email: str | None = None, organisation: str | None = None, _bootstrap: bool = False) -> dict:
    username = (username or "").strip().lower()
    if len(username) < 3 or not username.replace("_", "").replace(".", "").replace("-", "").isalnum():
        raise ValidationFailed("username must be 3+ chars (letters, digits, . _ -)")
    if role not in ROLE_PERMS:
        raise ValidationFailed(f"unknown role '{role}'")
    problems = password_problems(password)
    if problems:
        raise ValidationFailed("password needs: " + ", ".join(problems))
    if repo("users").find_one({"username": username}):
        raise Conflict("username already exists")
    u = repo("users").insert({"username": username, "password_hash": hash_password(password), "role": role, "active": True,
                              "full_name": full_name, "email": email, "organisation": organisation, "failed_logins": 0})
    audit(actor or u, "user.create", "user", u["_id"], {"username": username, "role": role, "bootstrap": _bootstrap})
    return public_user(u)


def login(username: str, password: str) -> dict:
    u = repo("users").find_one({"username": (username or "").strip().lower()})
    generic = Unauthorized("Invalid username or password.")
    if not u:
        verify_password(password or "", hash_password("dummy-for-timing"))  # equalise timing
        raise generic
    if not u.get("active", True):
        raise Unauthorized("Account is deactivated.")
    if u.get("failed_logins", 0) >= MAX_FAILED:
        audit(u, "login.locked")
        raise Unauthorized("Account locked after repeated failures. Ask an administrator to reset it.")
    if not verify_password(password or "", u["password_hash"]):
        repo("users").update(u["_id"], inc={"failed_logins": 1})
        audit(u, "login.failed", "user", u["_id"])
        raise generic
    repo("users").update(u["_id"], {"failed_logins": 0, "last_login_at": utcnow()})
    token, sess = issue_token(u)
    audit(u, "login.success", "user", u["_id"])
    return {"access_token": token, "token_type": "bearer", "expires_at": sess["expires_at"], "user": public_user(repo("users").get(u["_id"]))}


def logout(user: dict) -> None:
    revoke(user["_jti"])
    audit(user, "logout", "user", user["_id"])


def list_users() -> list[dict]:
    return [public_user(u) for u in repo("users").find({}, sort=[("username", 1)], limit=500)]


def update_user(actor: dict, user_id: str, role: str | None = None, active: bool | None = None, full_name: str | None = None,
                new_password: str | None = None) -> dict:
    u = repo("users").get(user_id, required=True)
    patch: dict = {}
    if role is not None:
        if role not in ROLE_PERMS:
            raise ValidationFailed("unknown role")
        if u["_id"] == actor["_id"] and role != "admin":
            raise ValidationFailed("You cannot remove your own administrator role.")
        patch["role"] = role
    if active is not None:
        if u["_id"] == actor["_id"] and not active:
            raise ValidationFailed("You cannot deactivate yourself.")
        patch["active"] = active
    if full_name is not None:
        patch["full_name"] = full_name
    if new_password:
        pr = password_problems(new_password)
        if pr:
            raise ValidationFailed("password needs: " + ", ".join(pr))
        patch["password_hash"] = hash_password(new_password)
        patch["failed_logins"] = 0
    if not patch:
        raise ValidationFailed("nothing to update")
    out = repo("users").update(user_id, patch)
    if "role" in patch or patch.get("active") is False or "password_hash" in patch:
        revoke_all_for_user(user_id)  # force re-login with new rights
    audit(actor, "user.update", "user", user_id, {k: v for k, v in patch.items() if k != "password_hash"} | ({"password_reset": True} if "password_hash" in patch else {}))
    return public_user(out)


def change_own_password(user: dict, old: str, new: str) -> None:
    if not verify_password(old, user["password_hash"]):
        raise Unauthorized("Current password incorrect.")
    pr = password_problems(new)
    if pr:
        raise ValidationFailed("password needs: " + ", ".join(pr))
    repo("users").update(user["_id"], {"password_hash": hash_password(new)})
    revoke_all_for_user(user["_id"])
    audit(user, "user.password_change", "user", user["_id"])
