import json
import sqlite3
from threading import Event

from sqlalchemy import select

from src.models import jobs
from src.modules import snapshots
from src.modules.destination import decode, physical
from src.services import imports
from src.utils.engine import connect


def status(engine, job):
    with engine.connect() as db:
        return db.execute(select(jobs).where(jobs.c.id == job)).one()


def run(engine, owner, path):
    job = imports.enqueue(engine, owner, "same.db", "abc")
    imports.convert(engine, path, job, Event())
    assert not path.exists()
    return status(engine, job)


def test_restart(engine, cfg, owner, tmp_path):
    path = tmp_path / "test.db"
    ids = []
    for n in (1, 2):
        db = sqlite3.connect(path)
        db.execute("create table sample(a integer)")
        db.execute("insert into sample values (?)", (n,))
        db.commit()
        db.close()
        result = run(engine, owner, path)
        assert result.stage == "ready", result.error
        ids.append(result.id)
    engine.dispose()
    new = connect(cfg.url)
    imports.recover(new, cfg.directory)
    for n, job in enumerate(ids, 1):
        item = status(new, job)
        catalog = json.loads(item.catalog)
        table = catalog["tables"][0]
        with (
            snapshots.database(new, job, item.name, catalog) as (dest, schema),
            dest.connect() as db,
        ):
            assert decode(table, db.execute(select(physical(table, schema))).one()) == (n,)
    new.dispose()


def fixture(path):
    db = sqlite3.connect(path)
    db.executescript("""
    CREATE TABLE empty(x);
    CREATE TABLE parent(a integer,b text, PRIMARY KEY(b,a)) WITHOUT ROWID;
    INSERT INTO parent VALUES(2,'z');
    CREATE TABLE child(a,b,twice INTEGER AS (a*2), FOREIGN KEY(b,a) REFERENCES parent(b,a));
    INSERT INTO child VALUES(2,'z');
    CREATE VIEW demo AS SELECT * FROM child;
    CREATE INDEX idx ON child(a);
    CREATE TRIGGER inert AFTER INSERT ON child BEGIN DELETE FROM child; END;
    CREATE TABLE "select"("a""🌐",b,c,d,e);
    CREATE TABLE invalid(raw);
    INSERT INTO invalid VALUES(cast(x'ff' as text));
    """)
    db.execute('CREATE TABLE "' + "wide" * 40 + '" (' + ",".join(f"x{i}" for i in range(300)) + ")")
    db.execute('INSERT INTO "' + "wide" * 40 + '" (x299) VALUES(1)')
    row = (-(2**63), "🌐\x00  ", b"", 1.2345678901234567, 9007199254740993)
    db.executemany(
        'INSERT INTO "select" VALUES(?,?,?,?,?)',
        [row] * 150
        + [
            (2**63 - 1, "", bytes(range(256)) * 5000, None, "007"),
            (None, "<script>", None, float("inf"), None),
        ],
    )
    db.commit()

    class Text(bytes):
        pass

    db.text_factory = Text
    expected = {}
    for (name,) in db.execute("SELECT name FROM sqlite_schema WHERE type='table'"):
        cursor = db.execute('SELECT * FROM "' + name.decode() + '"')
        expected[name.decode()] = ([c[0] for c in cursor.description], cursor.fetchall())
    db.close()
    return expected, Text


def test_fidelity(engine, tmp_path, owner):
    path = tmp_path / "source"
    expected, Text = fixture(path)
    job = run(engine, owner, path)
    assert job.stage == "ready", job.error
    catalog = json.loads(job.catalog)
    assert {obj["kind"] for obj in catalog["objects"]} == {"view", "trigger", "index"}
    assert [t["name"] for t in catalog["tables"]] == list(expected)
    for t in catalog["tables"]:
        names, rows = expected[t["name"]]
        assert [c["name"] for c in t["columns"]] == names
        assert t["verified"] and t["count"] == len(rows)
        if t["name"] == "child":
            assert t["columns"][2]["generated"] and len(t["foreignKeys"]) == 2
        if t["name"] == "parent":
            assert [c["pk"] for c in t["columns"]] == [2, 1]
        if t["name"] == "select":
            assert t["columns"][-1]["mapping"] == "mixed"
        with (
            snapshots.database(engine, job.id, job.name, catalog) as (dest, schema),
            dest.connect() as db,
        ):
            target = physical(t, schema)
            for src, dest in zip(
                rows, db.execute(select(target).order_by(target.c.ordinal)), strict=True
            ):
                for a, b in zip(src, decode(t, dest), strict=True):
                    if type(a) is Text:
                        assert (isinstance(b, str) and b.encode() == a) or (
                            type(b).__name__ == "RawText" and b == a
                        )
                    else:
                        assert type(a) is type(b) and a == b


def test_corrupt(engine, owner, tmp_path, monkeypatch):
    from sqlalchemy import inspect

    from src.modules import destination

    path = tmp_path / "input"
    fixture(path)
    verify = destination.verify

    def damage(engine, table, digest, stop, schema):
        if table["name"] == "parent":
            target = physical(table, schema)
            with engine.begin() as db:
                db.execute(target.update().values(c0=99))
        verify(engine, table, digest, stop, schema)

    monkeypatch.setattr(destination, "verify", damage)
    before = set(inspect(engine).get_table_names())
    job = run(engine, owner, path)
    assert job.stage == "failed" and "SHA-256" in job.error and not job.catalog
    assert set(inspect(engine).get_table_names()) == before
    assert not snapshots.exists(engine, snapshots.database_name(engine, job.id, job.name))


def test_unsupported(engine, owner, tmp_path):
    path = tmp_path / "input"
    for data in [b"encrypted" * 1024, b"SQLite format 3\0" + b"x" * 4096]:
        path.write_bytes(data)
        assert run(engine, owner, path).stage == "failed"
    db = sqlite3.connect(path)
    db.execute("CREATE VIRTUAL TABLE v USING fts5(body)")
    db.close()
    assert "Virtual" in run(engine, owner, path).error


def test_interrupted_and_retry(cfg, engine, owner, monkeypatch):
    import pytest
    from sqlalchemy import inspect

    from src.modules import destination

    class PowerLoss(BaseException):
        pass

    imports.recover(engine, cfg.directory)
    path = cfg.directory / "upload-test.part"
    fixture(path)
    ready = run(engine, owner, path)
    assert ready.stage == "ready"
    before = set(inspect(engine).get_table_names())
    for method in ("encode", "verify"):
        fixture(path)
        job = imports.enqueue(engine, owner, "same.db", "abc")

        def stop(*args):
            raise PowerLoss

        with monkeypatch.context() as m, pytest.raises(PowerLoss):
            m.setattr(destination, method, stop)
            imports.convert(engine, path, job, Event())
        assert status(engine, job).stage in ("copying", "verifying")
        name = snapshots.database_name(engine, job, "same.db")
        assert snapshots.exists(engine, name)
        path.write_bytes(b"partial")
        engine.dispose()
        imports.recover(engine, cfg.directory)
        assert not path.exists()
        assert status(engine, job).stage == "failed"
        assert not snapshots.exists(engine, name)
        assert set(inspect(engine).get_table_names()) == before
        assert status(engine, ready.id).stage == "ready"
    fixture(path)
    assert run(engine, owner, path).stage == "ready"
