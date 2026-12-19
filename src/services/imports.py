import hashlib
import json
import sqlite3
import time
from uuid import uuid4

from sqlalchemy import inspect, select, update

from src.exceptions import Problem
from src.models import jobs
from src.modules import destination, layout, reader, snapshots

BATCH_BYTES = 1024**2


def enqueue(engine, owner, name, digest):
    job = uuid4().hex
    now = int(time.time())
    with engine.begin() as db:
        db.execute(
            jobs.insert().values(
                id=job,
                owner=owner,
                name=name,
                sha256=digest,
                stage="queued",
                progress=0,
                created=now,
                updated=now,
            )
        )
    return job


def change(engine, job, stage, progress, **extra):
    with engine.begin() as db:
        changed = db.execute(
            update(jobs)
            .where(jobs.c.id == job, jobs.c.stage != "ready")
            .values(stage=stage, progress=progress, updated=int(time.time()), **extra)
        )
        if not changed.rowcount:
            raise RuntimeError


def fail(engine, job, message):
    with engine.connect() as db:
        row = db.execute(
            select(jobs.c.name, jobs.c.catalog).where(jobs.c.id == job, jobs.c.stage != "ready")
        ).first()
    if not row:
        return
    change(engine, job, "failed", 0, error=message)
    if row.catalog:
        catalog = json.loads(row.catalog)
        if "database" in catalog:
            snapshots.discard(engine, job, row.name, catalog)
        change(engine, job, "failed", 0, catalog=None, error=message)


def recover(engine, directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    for path in directory.glob("upload-*.part"):
        path.unlink()
    with engine.connect() as db:
        interrupted = db.execute(
            select(jobs.c.id, jobs.c.error).where(
                jobs.c.stage != "ready", (jobs.c.stage != "failed") | jobs.c.catalog.is_not(None)
            )
        ).all()
    for job, error in interrupted:
        fail(engine, job, error or "Import interrupted. Upload your backup again.")


def copy(engine, db, table, advance, schema):
    target = destination.physical(table, schema)
    target.create(engine)
    row_limit = db.getlimit(sqlite3.SQLITE_LIMIT_LENGTH)
    # Keep compiled statements only for this table's batches. Each snapshot
    # creates unique SQLAlchemy objects that the shared pool never reuses.
    compiled = {}
    insert = target.insert()
    digest = hashlib.sha256()
    batch = []
    size = count = 0

    def flush():
        with engine.begin() as dest:
            dest.execution_options(compiled_cache=compiled).execute(insert, batch)
        advance(len(batch))
        batch.clear()

    for count, row in enumerate(reader.records(db, table), 1):
        record, length = destination.encode(table, row, count, digest, row_limit)
        batch.append(record)
        size += length
        if size >= BATCH_BYTES or len(batch) >= 128:
            flush()
            size = 0
    if batch:
        flush()
    if count != table["count"]:
        raise Problem("Source row count changed.")
    table["digest"] = digest.hexdigest()
    destination.build_indexes(engine, target, table)


def convert(engine, path, job, stop):
    # PyMySQL may expand each binary byte to two hex characters plus copies.
    row_mib = 4 if engine.dialect.name == "mysql" else 16
    try:
        change(engine, job, "validating", 3)
        with reader.source(path, stop, row_mib * 1024**2) as db:
            catalog = reader.discover(db)
            layout.prepare(catalog, engine.dialect.name == "mysql")
            with engine.connect() as meta:
                filename = meta.execute(select(jobs.c.name).where(jobs.c.id == job)).scalar_one()
            name = snapshots.database_name(engine, job, filename)
            if snapshots.exists(engine, name):
                raise Problem("Snapshot location already exists. Nothing was overwritten.")
            catalog["database"] = name
            tables = catalog["tables"]
            # Record the cleanup target before any non-transactional DDL.
            change(engine, job, "copying", 10, catalog=json.dumps({"database": name}))
            total = sum(t["count"] for t in tables)
            done = 0
            last = 10

            def advance(n):
                nonlocal done, last
                if stop.is_set():
                    raise Problem("Import interrupted. Retry the upload.")
                done += n
                percent = 10 + done * 60 // max(1, total)
                if percent > last:
                    change(engine, job, "copying", percent)
                    last = percent

            try:
                snapshots.create(engine, name)
            except (FileExistsError, PermissionError):
                # A rejected allocation never grants ownership of an existing destination.
                change(
                    engine,
                    job,
                    "failed",
                    0,
                    catalog=None,
                    error="Cannot allocate snapshot. Check for a name conflict or missing database permissions.",
                )
                return
            with snapshots.database(engine, job, filename, catalog, writable=True) as (
                dest,
                schema,
            ):
                for table in tables:
                    copy(dest, db, table, advance, schema)
                original = reader.inventory(db)

                def column_names(c):
                    return [(t["name"], [col["name"] for col in t["columns"]]) for t in c["tables"]]

                if column_names(original) != column_names(catalog) or set(
                    inspect(dest).get_table_names(schema=schema)
                ) != {t["physical"] for t in tables}:
                    raise Problem("Table inventory mismatch.")
                for i, table in enumerate(tables):
                    change(engine, job, "verifying", 70 + i * 29 // len(tables))
                    destination.verify(dest, table, hashlib.sha256(), stop, schema)
                    if stop.is_set():
                        raise Problem("Verification interrupted. Retry the upload.")
        encoded = json.dumps(catalog)
        if len(encoded) > 4 * 1024**2:
            raise Problem("Verified catalog exceeds 4 MiB.")
        change(engine, job, "ready", 100, catalog=encoded)
    except Problem as exc:
        fail(engine, job, str(exc))
    except sqlite3.DataError:
        fail(engine, job, f"SQLite data exceeds the {row_mib} MiB row or value limit.")
    except (sqlite3.Error, UnicodeError):
        fail(
            engine,
            job,
            "Invalid, encrypted or unsupported SQLite data. Check integrity and row limits.",
        )
    except Exception:
        fail(
            engine,
            job,
            "Storage or conversion failed. Check free space, packet limits and database availability.",
        )
    finally:
        path.unlink(missing_ok=True)
