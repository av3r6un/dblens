import hmac
import json
import math
import re
from collections import OrderedDict
from threading import Lock

from sqlalchemy import and_, func, or_, select

from src.exceptions import Problem
from src.models import jobs
from src.modules import snapshots
from src.modules.codec import preview
from src.modules.destination import decode, physical


def listing(engine, owner, ready):
    fields = [jobs.c.id, jobs.c.name, jobs.c.stage, jobs.c.created, jobs.c.progress]
    query = select(*fields).where(jobs.c.owner == owner).order_by(jobs.c.created.desc(), jobs.c.id)
    if ready:
        query = query.where(jobs.c.stage == "ready")
    else:
        query = query.limit(30)
    with engine.connect() as db:
        return [dict(row) for row in db.execute(query).mappings()]


def lookup(engine, owner, job, ready=False):
    if not re.fullmatch("[0-9a-f]{32}", job):
        raise Problem("Snapshot not found.", 404)
    with engine.connect() as db:
        row = (
            db.execute(select(jobs).where(jobs.c.owner == owner, jobs.c.id == job))
            .mappings()
            .first()
        )
    if not row or (ready and row.stage != "ready"):
        raise Problem("Snapshot not found.", 404)
    if ready:
        return json.loads(row.catalog)
    result = {k: v for k, v in row.items() if k not in ("catalog", "owner")}
    if row.stage == "ready":
        catalog = json.loads(row.catalog)
        if "database" in catalog:
            result["storage"] = catalog["database"] + (
                ".sqlite" if engine.dialect.name == "sqlite" else ""
            )
        result["report"] = [
            {k: t[k] for k in ("name", "count", "verified", "digest")} for t in catalog["tables"]
        ]
    return result


class CatalogCache:
    """Immutable metadata only. Every hit still checks ownership and publication."""

    def __init__(self, budget=8 * 1024**2):
        self.budget = budget
        self.lock = Lock()
        self.entries = OrderedDict()
        self.size = 0

    def authorized(self, engine, owner, job):
        if not re.fullmatch("[0-9a-f]{32}", job):
            raise Problem("Snapshot not found.", 404)
        key = (owner, job)
        with self.lock:
            hit = self.entries.get(key)
            if hit:
                self.entries.move_to_end(key)
        query = select(jobs.c.name) if hit else select(jobs.c.name, jobs.c.catalog)
        with engine.connect() as db:
            row = db.execute(
                query.where(jobs.c.owner == owner, jobs.c.id == job, jobs.c.stage == "ready")
            ).first()
        if not row:
            raise Problem("Snapshot not found.", 404)
        if hit:
            return row.name, hit[1]
        catalog = json.loads(row.catalog)
        size = len(row.catalog)
        if size > self.budget:
            return row.name, catalog
        with self.lock:
            if key not in self.entries:
                self.entries[key] = (size, catalog)
                self.size += size
                while self.size > self.budget or len(self.entries) > 64:
                    self.size -= self.entries.popitem(last=False)[1][0]
        return row.name, catalog


def condition(target, col, op, value):
    field = target.c[col["id"]]
    kind = col["mapping"]
    if not col["comparable"] or len(value) > 512:
        raise ValueError
    if op == "null":
        return field.is_(None)
    if kind == "text":
        if op == "contains":
            return func.instr(field, value) > 0
    elif kind == "integer":
        value = int(value)
        if not -(2**63) <= value < 2**63:
            raise ValueError
    else:
        value = float(value)
        if not math.isfinite(value):
            raise ValueError
    if op == "eq":
        return field == value
    if op == "gt":
        return field > value
    if op == "lt":
        return field < value
    raise ValueError


def after(db, target, field, descending, anchor):
    """Seek from the last ordinal without exposing the sort value in a URL."""
    later = target.c.ordinal > anchor
    if field is None:
        return later
    value = db.execute(select(field).where(target.c.ordinal == anchor)).scalar_one()
    if value is None:
        tied = and_(field.is_(None), later)
        return tied if descending else or_(tied, field.is_not(None))
    different = or_(field < value, field.is_(None)) if descending else field > value
    return or_(different, and_(field == value, later))


def rows(engine, cfg, owner, job, table_id, params, cache):
    filename, catalog = cache.authorized(engine, owner, job)
    table = next((t for t in catalog["tables"] if t["id"] == table_id), None)
    if not table:
        raise Problem("Table not found.", 404)
    with snapshots.database(engine, job, filename, catalog) as (dest, schema), dest.connect() as db:
        # Each immutable snapshot has its own Table instances. Keep the shared
        # MySQL engine cache for the small set of application statements.
        db.execution_options(compiled_cache=None)
        if schema:
            db.exec_driver_sql("START TRANSACTION READ ONLY")
        try:
            return page(db, physical(table, schema), table, dict(params), cfg.secret, owner, job)
        except (ValueError, KeyError, OverflowError):
            raise Problem(
                "Invalid filter, sort or page. Check the column type and value."
            ) from None


def page(db, target, table, params, secret, owner, job):
    cols = {c["id"]: c for c in table["columns"]}
    query = select(target)
    if set(params) - {"sort", "dir", "filter", "op", "value", "limit", "cursor"}:
        raise ValueError
    size = int(params.get("limit", "50"))
    direction = params.get("dir", "asc")
    if not 1 <= size <= 200 or direction not in ("asc", "desc"):
        raise ValueError
    descending = direction == "desc"
    field = None
    if "sort" in params or "dir" in params:
        col = cols[params["sort"]]
        if not col["sortable"]:
            raise ValueError
        field = target.c[col["id"]]
        query = query.order_by(field.desc() if descending else field.asc())
    if set(params) & {"filter", "op", "value"}:
        query = query.where(
            condition(target, cols[params["filter"]], params["op"], params.get("value", ""))
        )
    token = params.pop("cursor", None)

    def cursor(start, anchor, total):
        data = json.dumps(
            [owner, job, table["id"], params, start, anchor, total], sort_keys=True
        ).encode()
        return f"{start}.{anchor}.{total}." + hmac.digest(secret, data, "sha256").hex()

    start = 0
    total = table["count"]
    if token is not None:
        raw_start, raw_anchor, raw_total, _ = token.split(".")
        start, anchor, total = map(int, (raw_start, raw_anchor, raw_total))
        if not hmac.compare_digest(token.encode(), cursor(start, anchor, total).encode()):
            raise ValueError
        query = query.where(after(db, target, field, descending, anchor))
    elif "filter" in params:
        total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    records = []
    budget = 0
    stmt = query.order_by(target.c.ordinal).limit(size)
    with db.execution_options(stream_results=True, max_row_buffer=1).execute(stmt) as result:
        for row in result:
            cells = [preview(v) for v in decode(table, row)]
            records.append({"ordinal": row[0], "cells": cells})
            budget += sum(64 + len(c["value"] or "") for c in cells)
            if budget >= 1024**2:
                break
    end = start + len(records)
    return {
        "rows": records,
        "start": start,
        "total": total,
        "next": cursor(end, records[-1]["ordinal"], total) if records and end < total else None,
    }
