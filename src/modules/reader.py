import json
import sqlite3
import time
from contextlib import closing, contextmanager
from uuid import uuid4

from src.exceptions import Problem
from src.modules.codec import storage, text_value


@contextmanager
def source(path, stop, row_limit):
    with path.open("rb") as f:
        if f.read(16) != b"SQLite format 3\0":
            raise Problem("Expected an unencrypted SQLite backup. Export a standalone file.")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        if hasattr(db, "enable_load_extension"):
            db.enable_load_extension(False)
        if hasattr(sqlite3, "SQLITE_DBCONFIG_DEFENSIVE"):
            db.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, row_limit)
        db.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        db.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 1024**2)
        deadline = time.monotonic() + 1800
        db.set_progress_handler(lambda: stop.is_set() or time.monotonic() > deadline, 10000)
        if db.execute("PRAGMA encoding").fetchone()[0] != "UTF-8":
            raise Problem("Only UTF-8 SQLite databases can be verified byte for byte.")
        if db.execute("PRAGMA integrity_check(1)").fetchone() != ("ok",):
            raise Problem("SQLite integrity check failed. Create a fresh backup.")
        yield db


def records(db, table):
    name = table["name"].replace('"', '""')
    db.text_factory = text_value
    try:
        yield from db.execute(f'SELECT * FROM main."{name}" NOT INDEXED')
    finally:
        db.text_factory = str


def index_keys(db, name, columns):
    """Only reconstruct plain binary column indexes. Never execute source definitions."""
    pk = [c["id"] for c in sorted(columns, key=lambda c: c["pk"]) if c["pk"]]
    keys = [pk] if pk else []
    for _, index, _, _, partial in db.execute("SELECT * FROM pragma_index_list(?)", (name,)):
        if partial:
            continue
        parts = db.execute(
            'SELECT cid,coll FROM pragma_index_xinfo(?) WHERE "key"=1 ORDER BY seqno', (index,)
        ).fetchall()
        if not parts or any(cid < 0 or collation != "BINARY" for cid, collation in parts):
            continue
        key = [columns[cid]["id"] for cid, _ in parts]
        if key not in keys:
            keys.append(key)
        if len(keys) >= 16:
            break
    return keys


def inventory(db):
    catalog = {"tables": [], "objects": []}
    budget = 0
    total_columns = 0
    for kind, name, parent, sql in db.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY rowid"
    ):
        if name[:7].lower() == "sqlite_":
            continue
        if kind != "table":
            catalog["objects"].append(dict(kind=kind, name=name, table=parent, sql=sql))
        else:
            cols = []
            for cid, label, decl, required, default, pk, hidden in db.execute(
                "SELECT * FROM pragma_table_xinfo(?)", (name,)
            ):
                if hidden == 1:
                    raise Problem("Hidden columns are unsupported.")
                cols.append(
                    dict(
                        id=f"c{cid}",
                        name=label,
                        declared=decl,
                        pk=pk,
                        generated=hidden > 1,
                        required=bool(required),
                        mapping="null",
                    )
                )
            total_columns += len(cols)
            if total_columns > 20000:
                raise Problem("More than 20,000 columns in this database.")
            if not cols or len(catalog["tables"]) >= 512:
                raise Problem("Unreadable schema or more than 512 tables.")
            fks = [
                dict(zip(("id", "seq", "table", "from", "to", "update", "delete", "match"), row))
                for row in db.execute("SELECT * FROM pragma_foreign_key_list(?)", (name,))
            ]
            catalog["tables"].append(
                dict(
                    id=uuid4().hex,
                    name=name,
                    sql=sql,
                    columns=cols,
                    foreignKeys=fks,
                    indexKeys=index_keys(db, name, cols),
                    count=0,
                )
            )
        budget += len(sql or "") + len(name) + len(parent)
        if budget > 1024**2 or len(catalog["objects"]) > 4096:
            raise Problem("Schema exceeds the metadata budget.")
    if not catalog["tables"]:
        raise Problem("No user tables found in this backup.")
    if len(json.dumps(catalog)) > 4 * 1024**2:
        raise Problem("Catalog exceeds 4 MiB.")
    return catalog


def discover(db):
    for _, _, kind, *_ in db.execute("PRAGMA main.table_list"):
        if kind in ("virtual", "shadow"):
            raise Problem("Virtual tables cannot be copied faithfully. Materialize them first.")
    catalog = inventory(db)
    for table in catalog["tables"]:
        for row in records(db, table):
            table["count"] += 1
            for col, value in zip(table["columns"], row, strict=True):
                if value is None:
                    continue
                kind = storage(value)
                if kind == "encoded":
                    col["encoded"] = True
                if isinstance(value, str) and len(value.encode()) > 1024:
                    col["long"] = True
                if col["mapping"] == "null":
                    col["mapping"] = kind
                elif col["mapping"] != kind:
                    col["mapping"] = "mixed"
    return catalog
