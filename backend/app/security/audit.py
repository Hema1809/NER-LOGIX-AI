"""Append-only audit log."""
from __future__ import annotations

import logging

from app.repositories import repo
from app.utils.helpers import utcnow

log = logging.getLogger("ner.audit")


def audit(actor: dict | None, action: str, entity_type: str = "", entity_id: str = "", details: dict | None = None) -> None:
    try:
        repo("audit_logs").insert({
            "action": action, "entity_type": entity_type, "entity_id": entity_id,
            "actor_id": (actor or {}).get("_id") or (actor or {}).get("id"),
            "actor_username": (actor or {}).get("username"), "actor_role": (actor or {}).get("role"),
            "details": details or {}, "at": utcnow(),
        })
    except Exception as e:  # noqa: BLE001  an audit failure must never mask the main operation silently
        log.error("AUDIT WRITE FAILED for %s: %s", action, e)
