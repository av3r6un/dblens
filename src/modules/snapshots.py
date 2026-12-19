"""One destination per import, with all locations derived from server-owned metadata."""

import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import StaticPool
from sqlalchemy.schema import CreateSchema, DropSchema

from src.exceptions import Problem


def database_name(engine, job, filename):
    if not re.fullmatch("[0-9a-f]{32}", job):
        raise ValueError("Invalid job ID")
    stem = re.sub("[^a-z0-9]+", "_", Path(filename).stem.lower()).strip("_")[:18] or "snapshot"
    if engine.dialect.name == "sqlite":
        return f"{stem}_{job}"
    prefix = "dblenstest" if engine.url.database.endswith("_test") else "dblenssnap"
    return f"{prefix}_{stem}_{job}"


def sqlite_path(engine, name):
    return Path(engine.url.database).resolve().parent / "databases" / (name + ".sqlite")


def location(engine, job, filename, catalog):
    name = database_name(engine, job, filename)
    if catalog.get("database") != name:
        raise Problem("Snapshot location is invalid or uses an older layout.", 409)
    return name


def exists(engine, name):
    if engine.dialect.name == "sqlite":
        path = sqlite_path(engine, name)
        return path.exists() or path.is_symlink()
    return inspect(engine).has_schema(name)


def create(engine, name):
    if engine.dialect.name == "sqlite":
        path = sqlite_path(engine, name)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.touch(mode=0o600, exist_ok=False)
    else:
        try:
            with engine.begin() as db:
                db.execute(CreateSchema(name))
        except DBAPIError as exc:
            if exc.orig.args[0] == 1007:
                raise FileExistsError from None
            if exc.orig.args[0] == 1044:
                raise PermissionError from None
            raise


def discard(engine, job, filename, catalog):
    name = location(engine, job, filename, catalog)
    if engine.dialect.name == "sqlite":
        path = sqlite_path(engine, name)
        for suffix in ("-journal", "-wal", "-shm", ""):
            Path(str(path) + suffix).unlink(missing_ok=True)
    else:
        with engine.begin() as db:
            db.execute(DropSchema(name, if_exists=True))


@contextmanager
def database(engine, job, filename, catalog, *, writable=False):
    name = location(engine, job, filename, catalog)
    if engine.dialect.name == "mysql":
        # Explicit schema on every Table. Never switch a pooled connection with USE.
        yield engine, name
        return
    path = sqlite_path(engine, name)
    if not path.is_file() or path.is_symlink():
        raise Problem("Snapshot file unavailable. Check storage or restore the backup.", 503)
    uri = path.as_uri() + ("?mode=rw" if writable else "?mode=ro")
    # Refuse to create an empty file if a snapshot goes missing.
    dest = create_engine(
        "sqlite://",
        creator=lambda: sqlite3.connect(uri, uri=True),
        # One connection per worker operation, reused across import batches.
        poolclass=StaticPool,
        hide_parameters=True,
    )
    try:
        yield dest, None
    finally:
        dest.dispose()
