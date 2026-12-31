"""An in-memory, ASYNC Mongo stand-in for driving the real app over HTTP.

For tests that send real requests through server.app -- every middleware, every
dependency, the real JWT -- where the only thing replaced is the database.

Supports the filter operators the auth and record paths use: equality (incl.
dotted paths), $ne, $in, $nin, $exists, $gt/$gte/$lt/$lte, $regex, $or, $and.
AN OPERATOR IT DOES NOT KNOW RAISES rather than matching or not matching: a
fake that silently answers "no match" to a filter it cannot read is how a
security test goes green on a query that never ran.

aggregate() runs $match, $sort, $skip, $limit, $set and an inclusion $project,
with the expressions in `evaluate`; anything else raises, as above.

NOT A REAL SERVER: no indexes, no operator projections (plain ones are honoured), no
concurrency. Use it to prove who REACHES a handler, not how Mongo behaves.
"""
from __future__ import annotations

import copy
import re

from bson import ObjectId

_MISSING = object()


def _get(doc, path):
    cur = doc
    for p in path.split("."):
        if isinstance(cur, dict) and p in cur:
            cur = cur[p]
        else:
            return _MISSING
    return cur


def _eq(a, b):
    if isinstance(a, ObjectId) or isinstance(b, ObjectId):
        return str(a) == str(b)
    return a == b


def _cmp(val, op, arg):
    if op == "$ne":
        return not _eq(None if val is _MISSING else val, arg)
    if op == "$in":
        v = None if val is _MISSING else val
        if isinstance(v, list):
            return any(_eq(x, a) for x in v for a in arg)
        return any(_eq(v, a) for a in arg)
    if op == "$nin":
        return not _cmp(val, "$in", arg)
    if op == "$exists":
        return (val is not _MISSING) == bool(arg)
    if op in ("$gt", "$gte", "$lt", "$lte"):
        if val is _MISSING or val is None:
            return False
        return {"$gt": val > arg, "$gte": val >= arg,
                "$lt": val < arg, "$lte": val <= arg}[op]
    if op == "$regex":
        return val is not _MISSING and isinstance(val, str) and re.search(arg, val) is not None
    if op == "$options":
        return True
    if op == "$elemMatch":          # one element of the list that meets every condition of `arg`
        return isinstance(val, list) and any(
            matches({"x": x}, {"x": arg}) if all(str(k).startswith("$") for k in arg)
            else isinstance(x, dict) and matches(x, arg) for x in val)
    raise NotImplementedError(f"async_fake_mongo: operator {op!r}")


def matches(doc, flt) -> bool:
    for k, v in (flt or {}).items():
        if k == "$or":
            if not any(matches(doc, f) for f in v):
                return False
            continue
        if k == "$and":
            if not all(matches(doc, f) for f in v):
                return False
            continue
        if k.startswith("$"):
            raise NotImplementedError(f"async_fake_mongo: top-level {k!r}")
        val = _get(doc, k)
        if isinstance(v, dict) and v and all(str(x).startswith("$") for x in v):
            if "$regex" in v and "i" in str(v.get("$options", "")):
                v = dict(v, **{"$regex": "(?i)" + v["$regex"]})
            if not all(_cmp(val, op, arg) for op, arg in v.items()):
                return False
        else:
            if val is _MISSING:
                if v is not None:
                    return False
            elif isinstance(val, list) and not isinstance(v, list):
                if not any(_eq(x, v) for x in val):
                    return False
            elif not _eq(val, v):
                return False
    return True


def _kept(doc, paths):
    """`doc` with only these dotted paths, as an inclusion projection returns it (a list keeps every element, cut the same way)."""
    out = {}
    for k in dict.fromkeys(p[0] for p in paths):
        if k not in doc:
            continue
        rest = [p[1:] for p in paths if p[0] == k]
        v = doc[k]
        if any(not r for r in rest):
            out[k] = v
        elif isinstance(v, dict):
            out[k] = _kept(v, rest)
        elif isinstance(v, list):
            out[k] = [_kept(x, rest) for x in v if isinstance(x, dict)]
    return out


def _dropped(doc, paths):
    out = {}
    for k, v in doc.items():
        rest = [p[1:] for p in paths if p[0] == k]
        if any(not r for r in rest):
            continue
        if rest and isinstance(v, dict):
            v = _dropped(v, rest)
        elif rest and isinstance(v, list):
            v = [_dropped(x, rest) if isinstance(x, dict) else x for x in v]
        out[k] = v
    return out


def project(doc, projection):
    """THE FIELDS A QUERY ASKS FOR AND NO OTHERS, as Mongo returns them. A fake that hands back the whole row hides a field
    the code reads and never asked for: 39 letters were listed as unread sheets on the live server and in no test. An
    operator projection ($slice, $elemMatch) is passed through whole."""
    if not projection:
        return doc
    if isinstance(projection, (list, tuple)):
        projection = {k: 1 for k in projection}
    if any(isinstance(v, (dict, str)) for v in projection.values()):
        return doc
    if projection.get("_id", 1):
        doc.setdefault("_id", ObjectId())       # a stored document always has one, also one a test put in `docs` itself
    keep = [k.split(".") for k, v in projection.items() if v and k != "_id"]
    if keep or projection.get("_id"):
        return _kept(doc, keep + ([["_id"]] if projection.get("_id", 1) else []))
    return _dropped(doc, [k.split(".") for k, v in projection.items() if not v])


def evaluate(expr, doc, names=None):
    """A Mongo aggregation expression over one document, as the manual states
    it: a path that is not there gives a missing value, and a missing value is
    left out of an object. $substrCP and $regexMatch refuse what Mongo refuses."""
    names = names or {}
    if isinstance(expr, str) and expr.startswith("$"):
        if expr.startswith("$$"):
            head, _, rest = expr[2:].partition(".")
            base = names[head]
            return base if not rest else (_get(base, rest) if isinstance(base, dict) else _MISSING)
        return _get(doc, expr[1:])
    if isinstance(expr, list):
        return [None if (v := evaluate(e, doc, names)) is _MISSING else v for e in expr]
    if not isinstance(expr, dict):
        return expr
    if not any(k.startswith("$") for k in expr):
        out = {k: evaluate(v, doc, names) for k, v in expr.items()}
        return {k: v for k, v in out.items() if v is not _MISSING}
    (op, arg), = expr.items()
    if op == "$cond":
        return evaluate(arg[1] if evaluate(arg[0], doc, names) else arg[2], doc, names)
    if op == "$eq":
        a, b = (evaluate(x, doc, names) for x in arg)
        return a == b
    if op == "$type":
        v = evaluate(arg, doc, names)
        return ("missing" if v is _MISSING else "null" if v is None else "bool" if isinstance(v, bool)
                else "string" if isinstance(v, str) else "object" if isinstance(v, dict)
                else "array" if isinstance(v, list) else "other")
    if op == "$isArray":
        return isinstance(evaluate(arg, doc, names), list)
    if op == "$size":
        v = evaluate(arg, doc, names)
        if not isinstance(v, list):
            raise TypeError("$size needs an array")
        return len(v)
    if op == "$regexMatch":
        v = evaluate(arg["input"], doc, names)
        if not isinstance(v, str):
            raise TypeError("$regexMatch needs a string")
        return re.search(arg["regex"], v) is not None
    if op == "$substrCP":
        v = evaluate(arg[0], doc, names)
        if not isinstance(v, str):
            raise TypeError("$substrCP needs a string")
        return v[arg[1]:arg[1] + arg[2]]
    if op == "$map":
        v = evaluate(arg["input"], doc, names)
        if not isinstance(v, list):
            raise TypeError("$map needs an array")
        done = [evaluate(arg["in"], doc, {**names, arg["as"]: x}) for x in v]
        return [None if x is _MISSING else x for x in done]
    if op == "$mergeObjects":
        out = {}
        for part in (evaluate(a, doc, names) for a in arg):
            if part is not None and part is not _MISSING:
                if not isinstance(part, dict):
                    raise TypeError("$mergeObjects needs objects")
                out.update(part)
        return out
    raise NotImplementedError(f"async_fake_mongo: expression {op!r}")


def run_pipeline(docs, pipeline):
    docs = [copy.deepcopy(d) for d in docs]
    for stage in pipeline:
        (op, arg), = stage.items()
        if op == "$match":
            docs = [d for d in docs if matches(d, arg)]
        elif op == "$sort":
            for field, way in reversed(list(arg.items())):
                docs.sort(key=lambda d: str(_get(d, field)), reverse=way < 0)
        elif op == "$skip":
            docs = docs[arg:]
        elif op == "$limit":
            docs = docs[:arg]
        elif op == "$set":
            for d in docs:
                values = {path: evaluate(e, d) for path, e in arg.items()}
                for path, value in values.items():
                    *into, last = path.split(".")
                    cur = d
                    for p in into:
                        cur = cur.setdefault(p, {})
                    cur.pop(last, None) if value is _MISSING else cur.__setitem__(last, value)
        elif op == "$project" and all(v == 1 and "." not in k for k, v in arg.items()):
            docs = [{k: d[k] for k in ("_id", *arg) if k in d} for d in docs]
        else:
            raise NotImplementedError(f"async_fake_mongo: stage {op!r}")
    return docs


class _Result:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class _Cursor:
    def __init__(self, docs):
        self._docs = docs

    def sort(self, *a, **k):
        return self

    def limit(self, n):
        self._docs = self._docs[:n] if n else self._docs
        return self

    def skip(self, n):
        self._docs = self._docs[n:]
        return self

    async def to_list(self, n=None):
        return [copy.deepcopy(d) for d in self._docs]

    def __aiter__(self):
        self._it = iter([copy.deepcopy(d) for d in self._docs])
        return self

    async def __anext__(self):
        try:
            return next(self._it)
        except StopIteration:
            raise StopAsyncIteration


class AsyncFakeCollection:
    def __init__(self, name):
        self.name = name
        self.docs: list = []
        self.writes: list = []

    def find(self, flt=None, projection=None, **kw):
        return _Cursor([project(d, projection) for d in self.docs if matches(d, flt)])

    def aggregate(self, pipeline, **kw):
        return _Cursor(run_pipeline(self.docs, pipeline))

    async def find_one(self, flt=None, projection=None, **kw):
        for d in self.docs:
            if matches(d, flt):
                return copy.deepcopy(project(d, projection))
        return None

    async def count_documents(self, flt=None, **kw):
        return sum(1 for d in self.docs if matches(d, flt))

    async def insert_one(self, doc, **kw):
        doc.setdefault("_id", ObjectId())
        # every Mongo collection has a unique index on _id: a second insert under one _id is refused, as on the server
        if any(_eq(d.get("_id"), doc["_id"]) for d in self.docs):
            from pymongo.errors import DuplicateKeyError
            raise DuplicateKeyError(f"E11000 duplicate key error collection: {self.name} index: _id_ dup key: {doc['_id']!r}")
        self.docs.append(copy.deepcopy(doc))
        self.writes.append(("insert", doc["_id"]))
        return _Result(inserted_id=doc["_id"])

    async def update_one(self, flt, update, upsert=False, **kw):
        for d in self.docs:
            if matches(d, flt):
                for k, v in (update.get("$set") or {}).items():
                    cur = d
                    parts = k.split(".")
                    for p in parts[:-1]:
                        cur = cur.setdefault(p, {})
                    cur[parts[-1]] = v
                for k in (update.get("$unset") or {}):
                    d.pop(k, None)
                for k, v in (update.get("$inc") or {}).items():
                    d[k] = (d.get(k) or 0) + v
                # $push, with or without $each, on a top-level or dotted list.
                for k, v in (update.get("$push") or {}).items():
                    cur = d
                    parts = k.split(".")
                    for p in parts[:-1]:
                        cur = cur.setdefault(p, {})
                    items = v["$each"] if isinstance(v, dict) and "$each" in v else [v]
                    cur.setdefault(parts[-1], []).extend(copy.deepcopy(items))
                self.writes.append(("update", d.get("_id")))
                return _Result(matched_count=1, modified_count=1, upserted_id=None)
        return _Result(matched_count=0, modified_count=0, upserted_id=None)

    async def find_one_and_update(self, flt, update, **kw):
        """The row after the update (server._claim_try asks for it so), or None."""
        found = next((d for d in self.docs if matches(d, flt)), None)
        if found is None:
            return None
        await self.update_one({"_id": found["_id"]}, update)
        return copy.deepcopy(found)

    async def update_many(self, flt, update, **kw):
        n = 0
        for d in self.docs:
            if matches(d, flt):
                await self.update_one({"_id": d["_id"]}, update)
                n += 1
        return _Result(matched_count=n, modified_count=n)

    async def insert_many(self, docs, ordered=True, **kw):
        # as the server does: `ordered=False` writes every other document, then says which ones it did not
        from pymongo.errors import BulkWriteError, DuplicateKeyError
        ids, wrong = [], []
        for i, d in enumerate(docs):
            try:
                ids.append((await self.insert_one(d)).inserted_id)
            except DuplicateKeyError as e:
                if ordered:
                    raise
                wrong.append({"index": i, "code": 11000, "errmsg": str(e)})
        if wrong:
            raise BulkWriteError({"writeErrors": wrong, "nInserted": len(ids)})
        return _Result(inserted_ids=ids)

    async def delete_one(self, flt=None, **kw):
        for i, d in enumerate(self.docs):
            if matches(d, flt):
                del self.docs[i]
                self.writes.append(("delete_one", d.get("_id")))
                return _Result(deleted_count=1)
        return _Result(deleted_count=0)

    async def delete_many(self, flt=None, **kw):
        keep = [d for d in self.docs if not matches(d, flt)]
        n = len(self.docs) - len(keep)
        self.docs[:] = keep
        self.writes.append(("delete_many", n))
        return _Result(deleted_count=n)

    async def create_index(self, *a, **k):
        return None


class AsyncFakeDB:
    def __init__(self):
        self._c = {}

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return self[name]

    def __getitem__(self, name):
        if name not in self._c:
            self._c[name] = AsyncFakeCollection(name)
        return self._c[name]

    async def list_collection_names(self):
        return list(self._c)
