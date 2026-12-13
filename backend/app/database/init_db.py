"""Create collections, validators and indexes in MongoDB. Idempotent.

Run:  python -m app.database.init_db"""
from __future__ import annotations

import logging

from app.database.client import get_db, is_mongo
from app.database.schema import COLLECTIONS

log = logging.getLogger("ner.db.init")


def _validator(spec: dict) -> dict:
    props = {}
    for f in spec.get("required", []):
        props.setdefault(f, {})
    for f, vals in spec.get("enums", {}).items():
        props[f] = {"enum": vals}
    return {"$jsonSchema": {"bsonType": "object", "required": spec.get("required", []), "properties": props}}


def init_database() -> dict:
    if not is_mongo():
        return {"backend": "memory", "collections": len(COLLECTIONS), "note": "no indexes needed for in-memory store"}
    db = get_db()
    existing = set(db.list_collection_names())
    created, index_count = [], 0
    for name, spec in COLLECTIONS.items():
        val = _validator(spec)
        if name not in existing:
            db.create_collection(name, validator=val, validationLevel="moderate")
            created.append(name)
        else:
            db.command("collMod", name, validator=val, validationLevel="moderate")
        for keys, opts in spec.get("indexes", []):
            db[name].create_index(keys, **opts)
            index_count += 1
    return {"backend": "mongodb", "created_collections": created, "indexes_ensured": index_count, "total_collections": len(COLLECTIONS)}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(init_database())
