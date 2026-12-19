import json
import sqlite3

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.dialects import mysql
from sqlalchemy.exc import OperationalError
from sqlalchemy.schema import CreateTable

from src.exceptions import Problem
from src.models import jobs
from src.modules import destination, layout, snapshots
from src.services import imports, preview
from tests.test_conversion import run, status


def make_sample(path):
    with sqlite3.connect(path) as db:
        db.executescript("""
        CREATE TABLE "order"("select" TEXT, "__dblens_ordinal" INTEGER, "ordinal" TEXT, "c0" INTEGER);
        CREATE INDEX ix_good ON "order"("select");
        CREATE INDEX ix_partial ON "order"("ordinal") WHERE "ordinal" IS NOT NULL;
        CREATE INDEX ix_function ON "order"(lower("ordinal"));
        """)
        db.executemany(
            'INSERT INTO "order" VALUES (?,?,?,?)',
            [
                (v, i, "test", i)
                for i, v in enumerate([None, "a", "a ", "a", None, "z", "", None, "a", "z"])
            ],
        )
    db.close()


def test_original_identifiers_and_indexes(engine, owner, tmp_path):
    path = tmp_path / "source"
    make_sample(path)
    job = run(engine, owner, path)
    assert job.stage == "ready", job.error
    catalog = json.loads(job.catalog)
    table = catalog["tables"][0]
    assert set(inspect(engine).get_table_names()) == {
        "alembic_version",
        "users",
        "sessions",
        "imports",
    }
    assert table["indexes"] == [["c0"]]
    with snapshots.database(engine, job.id, job.name, catalog) as (dest, schema):
        inspector = inspect(dest)
        assert inspector.get_table_names(schema=schema) == ["order"]
        names = [c["name"] for c in inspector.get_columns("order", schema=schema)]
        assert names == ["__dblens_ordinal_", "select", "__dblens_ordinal", "ordinal", "c0"]
        indexes = inspector.get_indexes("order", schema=schema)
        assert any(ix["column_names"] == ["select", "__dblens_ordinal_"] for ix in indexes)
        if schema:
            assert dest is engine
        else:
            assert snapshots.sqlite_path(engine, catalog["database"]).is_file()
            with dest.begin() as db, pytest.raises(OperationalError, match="readonly"):
                db.exec_driver_sql('DELETE FROM "order"')


def test_keyset(engine, cfg, owner, tmp_path):
    path = tmp_path / "source"
    make_sample(path)
    job = run(engine, owner, path)
    table = json.loads(job.catalog)["tables"][0]
    cache = preview.CatalogCache()

    def fetch(args):
        return preview.rows(engine, cfg, owner, job.id, table["id"], args, cache)

    for params, expected in [
        ({}, list(range(1, 11))),
        ({"sort": "c0", "dir": "asc"}, [1, 5, 8, 7, 2, 4, 9, 3, 6, 10]),
        ({"sort": "c0", "dir": "desc"}, [6, 10, 3, 2, 4, 9, 7, 1, 5, 8]),
        ({"sort": "c0", "dir": "desc", "filter": "c0", "op": "null"}, [1, 5, 8]),
        ({"sort": "c0", "dir": "asc", "filter": "c0", "op": "eq", "value": "a"}, [2, 4, 9]),
    ]:
        params["limit"] = "2"
        seen = []
        pages = []
        while True:
            result = fetch(params)
            assert result["total"] == len(expected)
            assert result["start"] == len(seen)
            pages.append((params, result))
            seen.extend(row["ordinal"] for row in result["rows"])
            if not result["next"]:
                break
            params = {**params, "cursor": result["next"]}
        assert seen == expected
        for args, result in reversed(pages):
            assert fetch(args) == result
        with pytest.raises(Problem):
            fetch({**params, "cursor": params["cursor"] + "0"})
    assert len(cache.entries) == 1
    # A cached catalog must never replace a fresh check for publication.
    with engine.begin() as db:
        db.execute(jobs.update().where(jobs.c.id == job.id).values(stage="failed"))
    with pytest.raises(Problem) as e:
        fetch({})
    assert e.value.status == 404
    with engine.begin() as db:
        db.execute(jobs.update().where(jobs.c.id == job.id).values(stage="ready"))


def test_location_collision(engine, owner, tmp_path):
    from threading import Event

    path = tmp_path / "source"
    make_sample(path)
    job = imports.enqueue(engine, owner, "same.db", "abc")
    name = snapshots.database_name(engine, job, "same.db")
    snapshots.create(engine, name)
    imports.convert(engine, path, job, Event())
    assert status(engine, job).stage == "failed"
    assert snapshots.exists(engine, name)
    snapshots.discard(engine, job, "same.db", {"database": name})


def test_mysql_identifiers():
    def column(i, name):
        return {"id": f"c{i}", "name": name, "mapping": "text"}

    table = {
        "name": "order",
        "id": "a" * 32,
        "columns": [
            column(i, n)
            for i, n in enumerate(
                [
                    "select",
                    "a`b",
                    "🌐",
                    "__dblens_column_2",
                    "x" * 65,
                    "__DBLENS_ORDINAL",
                    "DB_TRX_ID",
                ]
            )
        ],
    }
    catalog = {"tables": [table, {"name": "bad.table", "columns": []}]}
    layout.prepare(catalog, True)
    mapped = [c["physical"] for c in table["columns"]]
    assert mapped == [
        "select",
        "a`b",
        "__dblens_column_2_",
        "__dblens_column_2",
        "__dblens_column_4",
        "__DBLENS_ORDINAL",
        "__dblens_column_6",
    ]
    assert table["ordinal"] == "__dblens_ordinal_"
    assert catalog["tables"][1]["physical"] == "__dblens_table_1"
    target = destination.physical(table, "dblenssnap_example")
    ddl = str(CreateTable(target).compile(dialect=mysql.dialect()))
    assert "dblenssnap_example.`order`" in ddl and "`a``b`" in ddl
    assert "dblenssnap_example.`order`" in str(select(target).compile(dialect=mysql.dialect()))
