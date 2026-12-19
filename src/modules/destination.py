import re

from sqlalchemy import (
    BigInteger,
    Column,
    Double,
    Index,
    LargeBinary,
    MetaData,
    Table,
    Text,
    inspect,
    select,
)
from sqlalchemy.dialects.mysql import LONGBLOB, LONGTEXT
from sqlalchemy.types import UserDefinedType

from src.exceptions import Problem
from src.modules.codec import pack, unpack

binary = LargeBinary().with_variant(LONGBLOB(), "mysql")
types = {
    "blob": binary,
    "integer": BigInteger,
    "real": Double,
    "text": Text().with_variant(LONGTEXT(collation="utf8mb4_0900_bin"), "mysql"),
}


class NativeMixed(UserDefinedType):
    """SQLite BLOB affinity leaves each cell in its original storage class."""

    cache_ok = True

    def get_col_spec(self, **kw):
        return "BLOB"


def physical(table, schema=None):
    if not re.fullmatch("[0-9a-f]{32}", table["id"]):
        raise ValueError
    fields = (
        [Column("payload", binary)]
        if table["packed"]
        else [
            Column(
                c["physical"],
                NativeMixed() if c["nativeMixed"] else types.get(c["mapping"], binary),
                key=c["id"],
                quote=True,
            )
            for c in table["columns"]
        ]
    )
    return Table(
        table["physical"],
        MetaData(),
        Column(
            table["ordinal"],
            BigInteger,
            key="ordinal",
            primary_key=True,
            autoincrement=False,
            quote=True,
        ),
        *fields,
        schema=schema,
        quote=True,
        mysql_charset="utf8mb4",
        mysql_engine="InnoDB",
    )


def build_indexes(engine, target, table):
    """Non-unique access paths for comparable source keys, with stable duplicate order."""
    table["indexes"] = []
    cols = {c["id"]: c for c in table["columns"]}
    for key in table["indexKeys"]:
        if len(key) > 8 or len(set(key)) != len(key) or not all(cols[k]["sortable"] for k in key):
            continue
        options = {}
        if engine.dialect.name == "mysql":
            # LONGTEXT requires an index prefix. Bound the total utf8mb4 key length.
            lengths = {
                cols[k]["physical"]: min(191, 700 // len(key))
                for k in key
                if cols[k]["mapping"] == "text"
            }
            if lengths:
                options["mysql_length"] = lengths
        name = "ix_" + table["id"] + "_" + str(len(table["indexes"]))
        Index(name, *(target.c[k] for k in key), target.c.ordinal, **options).create(engine)
        table["indexes"].append(key)


def encode(table, row, ordinal, digest, row_limit):
    record = {"ordinal": ordinal}
    parts = []
    size = 0
    for col, value in zip(table["columns"], row, strict=True):
        data = pack(value)
        digest.update(data)
        size += len(data)
        if size > row_limit:
            raise Problem(f"A row exceeds the {row_limit // 1024**2} MiB conversion limit.")
        if table["packed"]:
            parts.append(data)
        else:
            record[col["id"]] = (
                value if value is None or col["nativeMixed"] or col["mapping"] in types else data
            )
    if parts:
        record["payload"] = b"".join(parts)
    return record, size


def decode(table, row):
    if table["packed"]:
        values = tuple(unpack(row[1]))
        if len(values) != len(table["columns"]):
            raise ValueError
        return values
    result = []
    for col, value in zip(table["columns"], row[1:], strict=True):
        if value is not None and not col["nativeMixed"] and col["mapping"] not in types:
            (value,) = unpack(value)
        result.append(value)
    return tuple(result)


def verify(engine, table, digest, stop, schema=None):
    target = physical(table, schema)
    columns = inspect(engine).get_columns(target.name, schema=schema)
    if [c["name"] for c in columns] != [c.name for c in target.c]:
        raise Problem("Destination column verification failed.")
    count = 0
    with engine.connect() as db:
        with db.execution_options(
            compiled_cache=None, stream_results=True, max_row_buffer=1
        ).execute(select(target).order_by(target.c.ordinal)) as result:
            for row in result:
                if stop.is_set():
                    raise Problem("Verification interrupted. Retry the upload.")
                count += 1
                if row[0] != count:
                    raise Problem("Unexpected row ordinal.")
                for value in decode(table, row):
                    digest.update(pack(value))
    if count != table["count"] or digest.hexdigest() != table["digest"]:
        raise Problem("Row count or typed SHA-256 verification failed. Nothing was published.")
    table["verified"] = True
