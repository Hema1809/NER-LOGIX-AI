"""A minimal in-memory implementation of the subset of the PyMongo API used by this project.

PURPOSE: unit tests and an optional no-MongoDB demo (DB_BACKEND=memory). It is NOT a
production store: data is lost on restart. MongoDB is the primary database."""
from __future__ import annotations

import copy
import re
from types import SimpleNamespace

_MISSING = object()


def _get(doc, path):
    cur = doc
    for p in path.split("."):
        if isinstance(cur, dict) and p in cur:
            cur = cur[p]
        else:
            return _MISSING
    return cur


def _cmp(a, b, op):
    try:
        return op(a, b)
    except TypeError:
        return False


def _cond(val, cond):
    if isinstance(cond, dict) and cond and all(k.startswith("$") for k in cond):
        for op, arg in cond.items():
            if op == "$in":
                vals = val if isinstance(val, list) else [val]
                if val is _MISSING or not any(v in arg for v in vals):
                    return False
            elif op == "$nin":
                vals = val if isinstance(val, list) else [val]
                if val is not _MISSING and any(v in arg for v in vals):
                    return False
            elif op == "$ne":
                if val is not _MISSING and val == arg:
                    return False
            elif op == "$eq":
                if val is _MISSING or val != arg:
                    return False
            elif op == "$exists":
                if (val is not _MISSING) != bool(arg):
                    return False
            elif op in ("$gt", "$gte", "$lt", "$lte"):
                if val is _MISSING or val is None:
                    return False
                fn = {"$gt": lambda a, b: a > b, "$gte": lambda a, b: a >= b,
                      "$lt": lambda a, b: a < b, "$lte": lambda a, b: a <= b}[op]
                if not _cmp(val, arg, fn):
                    return False
            elif op == "$regex":
                flags = re.I if "i" in cond.get("$options", "") else 0
                if val is _MISSING or not isinstance(val, str) or not re.search(arg, val, flags):
                    return False
            elif op == "$options":
                continue
            else:
                raise NotImplementedError(f"memory db: unsupported operator {op}")
        return True
    if val is _MISSING:
        return cond is None
    if isinstance(val, list) and not isinstance(cond, list):
        return cond in val
    return val == cond


def _match(doc, filt):
    for k, v in (filt or {}).items():
        if k == "$and":
            if not all(_match(doc, f) for f in v):
                return False
        elif k == "$or":
            if not any(_match(doc, f) for f in v):
                return False
        elif not _cond(_get(doc, k), v):
            return False
    return True


class _Cursor:
    def __init__(self, docs):
        self._docs = docs

    def sort(self, key, direction=1):
        keys = key if isinstance(key, list) else [(key, direction)]
        for k, d in reversed(keys):
            self._docs.sort(
                key=lambda x, k=k: (_get(x, k) is _MISSING or _get(x, k) is None, _get(x, k) if _get(x, k) not in (_MISSING, None) else 0),
                reverse=(d == -1),
            )
        return self

    def skip(self, n):
        self._docs = self._docs[n:]
        return self

    def limit(self, n):
        if n:
            self._docs = self._docs[:n]
        return self

    def __iter__(self):
        return iter(self._docs)

    def __len__(self):
        return len(self._docs)


class MemoryCollection:
    def __init__(self, name):
        self.name = name
        self._docs: dict = {}

    def insert_one(self, doc):
        doc = copy.deepcopy(doc)
        if "_id" not in doc:
            raise ValueError("memory db requires explicit _id")
        if doc["_id"] in self._docs:
            raise DuplicateKeyError(f"duplicate _id {doc['_id']}")
        self._docs[doc["_id"]] = doc
        return SimpleNamespace(inserted_id=doc["_id"])

    def insert_many(self, docs):
        return SimpleNamespace(inserted_ids=[self.insert_one(d).inserted_id for d in docs])

    def find(self, filt=None, projection=None):
        return _Cursor([copy.deepcopy(d) for d in self._docs.values() if _match(d, filt)])

    def find_one(self, filt=None, sort=None):
        cur = self.find(filt)
        if sort:
            cur.sort(sort)
        for d in cur:
            return d
        return None

    def count_documents(self, filt=None):
        return sum(1 for d in self._docs.values() if _match(d, filt))

    def distinct(self, key, filt=None):
        seen = []
        for d in self._docs.values():
            if _match(d, filt):
                v = _get(d, key)
                if v is not _MISSING and v not in seen:
                    seen.append(v)
        return seen

    @staticmethod
    def _apply(doc, update, inserting=False):
        for op, fields in update.items():
            if op == "$set":
                for k, v in fields.items():
                    cur = doc
                    parts = k.split(".")
                    for p in parts[:-1]:
                        cur = cur.setdefault(p, {})
                    cur[parts[-1]] = copy.deepcopy(v)
            elif op == "$unset":
                for k in fields:
                    doc.pop(k, None)
            elif op == "$inc":
                for k, v in fields.items():
                    doc[k] = (doc.get(k) or 0) + v
            elif op == "$push":
                for k, v in fields.items():
                    doc.setdefault(k, []).append(copy.deepcopy(v))
            elif op == "$addToSet":
                for k, v in fields.items():
                    lst = doc.setdefault(k, [])
                    if v not in lst:
                        lst.append(copy.deepcopy(v))
            elif op == "$setOnInsert":
                if inserting:
                    for k, v in fields.items():
                        doc[k] = copy.deepcopy(v)
            else:
                raise NotImplementedError(f"memory db: unsupported update op {op}")

    def update_one(self, filt, update, upsert=False):
        for _id, d in self._docs.items():
            if _match(d, filt):
                self._apply(d, update)
                return SimpleNamespace(matched_count=1, modified_count=1, upserted_id=None)
        if upsert:
            base = {k: v for k, v in (filt or {}).items() if not k.startswith("$") and not isinstance(v, dict)}
            self._apply(base, update, inserting=True)
            if "_id" not in base:
                import uuid
                base["_id"] = uuid.uuid4().hex
            self._docs[base["_id"]] = base
            return SimpleNamespace(matched_count=0, modified_count=0, upserted_id=base["_id"])
        return SimpleNamespace(matched_count=0, modified_count=0, upserted_id=None)

    def update_many(self, filt, update):
        n = 0
        for d in self._docs.values():
            if _match(d, filt):
                self._apply(d, update)
                n += 1
        return SimpleNamespace(matched_count=n, modified_count=n)

    def delete_one(self, filt):
        for _id, d in list(self._docs.items()):
            if _match(d, filt):
                del self._docs[_id]
                return SimpleNamespace(deleted_count=1)
        return SimpleNamespace(deleted_count=0)

    def delete_many(self, filt=None):
        ids = [i for i, d in self._docs.items() if _match(d, filt)]
        for i in ids:
            del self._docs[i]
        return SimpleNamespace(deleted_count=len(ids))

    def create_index(self, *a, **k):
        return None


class DuplicateKeyError(Exception):
    pass


class MemoryDatabase:
    def __init__(self):
        self._cols: dict = {}

    def __getitem__(self, name):
        return self._cols.setdefault(name, MemoryCollection(name))

    def list_collection_names(self):
        return list(self._cols)

    def command(self, *a, **k):
        return {"ok": 1}
